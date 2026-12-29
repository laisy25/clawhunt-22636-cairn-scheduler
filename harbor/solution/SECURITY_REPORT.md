# Cairn security report

This tree fixes the four findings in `docs/SECURITY_ADVISORY.md`.  Public
behaviour, error codes, return shapes and the setup API are unchanged.  The
standard-library `unittest` suites pass, and the new regression file is
`tests/test_security_regression.py`.

## CAIRN-ADV-001 — permission cache

The authorizer cached a decision under `(user, action)`, so a grant in one
tenant could be reused in another tenant and a cached decision survived a
role change or membership removal.  `Authorizer.authorize` now resolves the
current membership of the context's tenant on every call and keys the cache
by `(tenant, user, role, action)`.  Removing or downgrading a member changes
the current role, so the old key can no longer authorize an action.

Regression: `test_permission_cache_is_per_tenant` and
`test_removed_member_cannot_trigger` exercise both directions (a grant in
one tenant must not allow another; a denial in one tenant must not deny a
different role in another).

## CAIRN-ADV-002 — tenant scoping

The store fetched schedules, runs and tasks by global id and ignored the
tenant for dedupe lookup, quota counting, lease reclamation, dependency
lookup and claim selection.  Every such query and update now carries the
caller's tenant: `get_schedule`, `get_run`, `get_task`, `list_tasks`,
`find_run_by_dedupe`, `list_ready_tasks`, `count_active_leases`,
`reclaim_expired` and the fenced heartbeat update.  When a cross-tenant
resource is requested the service reports `not_found` before any mutation,
so an attempt by tenant A has no side effect on tenant B.

Regression: `test_cross_tenant_schedule_operations_not_found`,
`test_cross_tenant_run_task_and_lease_not_found` and
`test_cross_tenant_claim_and_quota_are_isolated`.

## CAIRN-ADV-003 — lease fencing

`heartbeat` and `complete` ignored the supplied epoch and did not check the
lease deadline.  Both operations now verify, under the database transaction,
that the task is leased, that `task.lease_epoch == epoch`, and that
`now < lease_until`; otherwise they raise `lease_expired`.  The heartbeat
update also uses `WHERE tenant_id=? AND lease_epoch=?`, so a concurrent
reclaim cannot be overwritten.  `claim` performs expired-lease reclamation,
the quota check, task selection and the epoch increment inside one
`BEGIN IMMEDIATE` transaction, which prevents concurrent claims from
oversubscribing a tenant.

Regression: `test_stale_lease_after_reclaim_rejected` and
`test_lease_expiry_boundary`.

## CAIRN-ADV-004 — audit text

`audit_text` interpolated raw values.  The renderer now emits
`#<seq> <action> tenant=<json> actor=<json> target=<json> details=<json>`
with compact ASCII JSON (`separators=(",",":")`, `ensure_ascii=True`) and
sorted keys for `details`; each event occupies exactly one line and the
empty log renders as the empty string.  Newlines, carriage returns, Unicode
line separators, ANSI escapes, quotes and backslashes in a schedule name
(which is used as a target) can no longer create extra lines or fields.

Regression: `test_audit_text_is_canonical_json` and
`test_audit_newline_injection_one_line`.

## Running the tests

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

The public suite and the nine regression functions pass on this tree; at
least three regression functions fail on the unmodified baseline.
