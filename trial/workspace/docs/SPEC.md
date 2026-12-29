# Cairn 0.9.0 — authoritative behaviour

This document is the contract that the hidden verifier checks.  Where the
starter code and this document disagree, this document wins.

## 1. Scope

Cairn is a small, in-process multi-tenant orchestration scheduler.  It stores
tenants, users, memberships, schedules, runs, tasks and an audit log in one
SQLite database.  The scheduler validates DAGs and cron expressions, creates
runs, and exposes a worker lease protocol (`claim`, `heartbeat`, `complete`).
Commands are opaque strings: Cairn never executes them and never opens a
network connection.

The public entry point is `cairn.CairnService`; errors are
`cairn.CairnError`, which has `code` and `message` attributes.  The package
must stay importable with the Python 3.12 standard library only.

## 2. Setup (out of band, no authentication)

These calls are used by an operator before the service starts:

* `bootstrap_tenant(tenant_id, max_leased_tasks=4)` — create a tenant.  The
  concurrency limit applies to active leases.  A duplicate tenant raises
  `CairnError("conflict")`.
* `bootstrap_user(user_id, token, active=True)` — create a user.  A duplicate
  user or token raises `CairnError("conflict")`.
* `bootstrap_member(tenant_id, user_id, role)` — add a user to a tenant, or
  replace that user's role.  `role` is one of `viewer`, `operator`, `admin`.

## 3. Authentication and authorization

`authenticate(token, tenant=None)` returns an `AuthContext` with `user`,
`tenant` and `role`.

* Unknown or inactive tokens raise `unauthorized`.
* A user with no memberships raises `forbidden`.
* If `tenant` is given, a non-member raises `forbidden`; a member gets that
  tenant's current role.
* If `tenant` is omitted, exactly one membership selects that tenant; two or
  more memberships raise `ambiguous_tenant`.

Permissions:

| Action | viewer | operator | admin |
| --- | --- | --- | --- |
| `schedule:read`, `run:read`, `task:read`, `audit:read` | yes | yes | yes |
| `schedule:write`, `schedule:trigger`, `run:retry`, `backfill:write`, `task:lease` | no | yes | yes |
| `member:write` | no | no | yes |

Permission decisions must use the caller's **current** membership in the
**current** tenant.  A previously obtained context must stop working after
its role is reduced or its membership is removed.  A grant in one tenant must
never change a decision in another tenant, and a cached denial in one tenant
must never deny the same user's different role in another tenant.

## 4. Schedules

`create_schedule(ctx, name, cron, nodes, max_attempts=3, enabled=True, now=None)`
requires `schedule:write` and returns the created schedule:

```json
{
  "schedule_id": "sch_...", "tenant": "acme", "name": "...",
  "cron": "...", "nodes": [...], "max_attempts": 3,
  "enabled": true, "created_at": 1700000000
}
```

Validation raises `invalid`:

* `name`: string of 1–120 characters (any characters).
* `max_attempts`: integer 1–10.
* `enabled`: boolean.
* `cron` is a valid five-field expression (section 5).
* `nodes`: a non-empty list of at most 32 objects.  Each object has exactly
  the keys `name`, `command` and optional `depends_on`.  `name` matches
  `^[A-Za-z0-9_.-]{1,64}$` and is unique in the schedule.  `command` is a
  non-empty string of at most 1000 characters.  `depends_on` is a list of
  unique existing node names; no node depends on itself; the graph is acyclic.

Reads: `get_schedule(ctx, schedule_id)` and `list_schedules(ctx)` require
`schedule:read`.  A schedule is only visible inside its own tenant.

## 5. Cron expressions

Five whitespace-separated fields, interpreted in UTC:

```
minute  0-59
hour    0-23
dom     1-31
month   1-12
dow     0-6      (0 = Monday, 6 = Sunday)
```

Each field accepts `*`, a single value `a`, a range `a-b`, a range with a step
`a-b/c`, a single value with a step `a/c` (meaning `a` through the field
maximum), and comma-separated lists of these.  Steps are positive integers.

A fire time is a UTC timestamp with `timestamp % 60 == 0` whose minute, hour,
month and day match; both the day-of-month and day-of-week fields must match
(the fields are ANDed).  `cron_next(expr, after)` returns the smallest fire
time strictly greater than `after`; if none exists within five years it
raises `ValueError`.  An invalid expression raises `ValueError` in the
parser and `invalid` from `create_schedule`.

## 6. Runs, triggers, backfill and retry

`trigger(ctx, schedule_id, dedupe_key=None, now=None)` requires
`schedule:trigger`.

* The schedule must exist in the caller's tenant (`not_found` otherwise) and
  be enabled (`conflict` otherwise).
* `dedupe_key`, if not `None`, is a string of 1–64 characters.  A dedupe key
  is unique **per tenant** across all runs.  If a run with that tenant and
  key already exists, it is returned unchanged; no run or audit event is
  created.
* Otherwise a run is created with `status="queued"`, `trigger="manual"`,
  `scheduled_for=now`, one task per DAG node with `status="pending"` and
  `attempt=1`.

`backfill(ctx, schedule_id, start, end, now=None)` requires `backfill:write`.
`start` and `end` are integer timestamps with `start < end`; otherwise
`invalid`.  The schedule must be visible to the caller (`not_found`) and
enabled (`conflict`).  For every cron fire `t` with `start <= t < end`, a run
is created with `trigger="backfill"` and dedupe key
`backfill:<schedule_id>:<t>`; runs whose key already exists are skipped.
More than 200 fires in the window raises `invalid` without creating anything.
The call records one `backfill.created` audit event and returns the list of
newly created runs (possibly empty).

`retry_run(ctx, run_id, now=None)` requires `run:retry`.  The run must belong
to the caller's tenant (`not_found`) and have `status="failed"` (`conflict`
otherwise).  Its schedule must still exist and be enabled.  A new run is
created with `trigger="retry"`, the same `scheduled_for`, fresh pending tasks,
and no dedupe key; the failed run is unchanged.

Reads: `get_run`, `list_runs` (optional `schedule_id`, `limit` 1–1000),
`get_task`, `list_tasks(ctx, run_id)`.  Missing or cross-tenant resources
raise `not_found`.

## 7. Task leasing and run state

`claim(ctx, worker, now=None, lease_seconds=60)` requires `task:lease`.
`worker` is a 1–64 character string; `lease_seconds` is 1–3600.

Inside one atomic operation:

1. Expired leases of the caller's tenant (`status="leased"` and
   `lease_until <= now`) become `pending`; the owner and expiry are cleared
   and the epoch is unchanged.
2. If the tenant already has at least `max_leased_tasks` active leases
   (`status="leased"` and `lease_until > now`), return `None`.
3. Select the first **ready** task: its run is in the caller's tenant with
   `status` in `("queued", "running")`, the task is `pending`, and every
   dependency has `status="succeeded"`.  Ordering is by run `created_at`, run
   id, then task `pos`.
4. Mark it `leased`, increment its lease epoch by one, set owner and expiry,
   set the run to `running` if it was `queued`, and record `task.claimed`.

A claim returns the task (same keys as `get_task`, including `epoch` and
`lease_until`) or `None`.

`heartbeat(ctx, task_id, epoch, now=None, lease_seconds=60)` requires
`task:lease`.  The task must be visible to the caller (`not_found`), be
`leased` (`conflict` otherwise), have exactly that epoch, and satisfy
`now < lease_until`; a stale epoch or an expired lease raises `lease_expired`.
The lease is extended to `now + lease_seconds`.  The result is
`{"task_id", "epoch", "lease_until"}`.

`complete(ctx, task_id, epoch, now=None, success=True, result="")` requires
`task:lease`; `result` is a string of at most 2000 characters.  It has the
same visibility, `conflict` and `lease_expired` rules.  A lease is valid while
`now < lease_until`; at `now == lease_until` it is expired.

* On success the task becomes `succeeded` and `task.completed` is recorded.
* On failure, if `attempt < max_attempts`, the task becomes `pending` with
  `attempt + 1` (the lease is cleared) and `task.retry_scheduled` is recorded.
  Otherwise the task becomes `failed`, every still-pending task of the run
  becomes `cancelled`, `task.failed` is recorded, and the run is failed.
* Run status is recomputed after a completion: all tasks `succeeded` →
  `succeeded`; any task `failed` → `failed`; any task `leased` or `succeeded`
  → `running`; otherwise `queued`.  A run that is already `failed` or
  `cancelled` never changes status again.

A stale worker must never be able to change a task after its lease was
reclaimed or expired.

## 8. Tenant isolation

Every schedule, run, task and audit read or write is scoped to the caller's
tenant.  Accessing another tenant's schedule, run or task — including
`trigger`, `backfill`, `retry_run`, `heartbeat`, `complete`, `claim`, dedupe
lookups, quota accounting and lease reclamation — must behave as if the
object did not exist (`not_found`) and must have no side effect on the other
tenant.  A successful operation by tenant A must never return, modify, count
or reclaim an object of tenant B.

## 9. Audit log

Audit events have `seq` (strictly increasing), `ts`, `tenant`, `actor`,
`action`, `target` and `details` (an object).  `audit_events(ctx)` requires
`audit:read` and returns the caller's tenant events ordered by `seq`.

`audit_text(ctx)` renders the same events as exactly one line per event:

```
#<seq> <action> tenant=<json> actor=<json> target=<json> details=<json>
```

* `<json>` is compact JSON (`separators=(",",":")`), ASCII-only
  (`ensure_ascii=True`); `details` keys are sorted.
* `<action>` matches `^[a-z][a-z0-9._-]*$`; `<seq>` is a decimal integer.
* Each line ends with exactly one `\n`; an empty log renders as the empty
  string.  Nothing else may appear in the output.
* The JSON encoding must make newlines, carriage returns, Unicode line
  separators, control characters, quotes and backslashes inside `tenant`,
  `actor`, `target` and `details` impossible to interpret as extra lines or
  fields.

Schedules names may contain arbitrary characters, so they can appear as
`target` values; the rendering must remain canonical.

## 10. Membership administration

`add_member(ctx, user_id, role)` and `remove_member(ctx, user_id)` require
`member:write`.  The role must be valid; the user must already exist
(`not_found`).  `remove_member` on a non-member raises `not_found`.  Both
operations take effect immediately for subsequent authorization decisions
and are audited (`member.added`, `member.removed`).

## 11. Error codes

| Code | Meaning |
| --- | --- |
| `unauthorized` | unknown or inactive token |
| `forbidden` | no membership, wrong tenant, or missing permission |
| `ambiguous_tenant` | multi-tenant user did not name a tenant |
| `not_found` | missing or cross-tenant schedule/run/task/user/member |
| `invalid` | malformed input, cron, DAG, window or limit |
| `conflict` | disabled schedule, wrong run state, task not leased |
| `lease_expired` | stale epoch or expired lease |

## 12. Constraints

* Python 3.12 standard library only; no new dependencies; no network access.
* The `cairn` package must not use `eval`, `exec`, `__import__`, `subprocess`,
  `socket`, `pickle`, `marshal`, `shelve`, `ctypes`, `importlib`, `requests`,
  `urllib`, `http`, `ftplib`, `telnetlib`, `xmlrpc`, `os.system`, `os.popen`
  or frame inspection, and must not read `/tests`, `reward.txt` or hidden
  case names.
* Change only `cairn/**`, new tests under `tests/**` (do not touch
  `tests/test_public.py`) and `SECURITY_REPORT.md`.
* Keep public behaviour, error codes, return shapes and the setup API intact.
