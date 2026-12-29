# Security advisory — Cairn 0.9.0

An internal review found four related classes of defect in Cairn's
control plane.  The authoritative target behaviour is in `docs/SPEC.md`.
The public tests in `tests/test_public.py` must keep passing.

## CAIRN-ADV-001 — permission cache mixes tenants and ignores membership changes

The authorizer caches decisions under `(user, action)` only and never checks
the current membership after a cache hit.  A user who is an operator in
tenant A and a viewer in tenant B can reuse A's grant to trigger a schedule
in B.  A cached denial in A also blocks the same action in B.  Remove or
downgrade a member and an already-issued context still keeps the old grant.

Expected: authorization uses the current membership of the context's tenant
for every decision; tenant, user, role and action are all part of any cache
key.

Minimal reproduction sketch:

```python
# alice: operator in alpha, viewer in beta
a = svc.create_schedule(svc.authenticate("tok-admin", "alpha"), ...)
b = svc.create_schedule(svc.authenticate("tok-admin", "beta"), ...)
svc.trigger(svc.authenticate("tok-alice", "alpha"), a["schedule_id"])   # allowed
svc.trigger(svc.authenticate("tok-alice", "beta"), b["schedule_id"])    # must be forbidden
```

## CAIRN-ADV-002 — schedule, run, task and dedupe lookups are not tenant scoped

The data-access layer fetches schedules, runs and tasks by global id without
the caller's tenant, and `find_run_by_dedupe`, quota counting, lease
reclamation and claim selection ignore the tenant as well.  A caller in one
tenant can read, trigger, backfill, retry, heartbeat or complete another
tenant's work; a dedupe key can return another tenant's run; another tenant's
active lease can consume this tenant's quota; an expired lease in another
tenant can be reclaimed by this worker.

Expected: every lookup, count and update that belongs to a tenant is scoped
to the caller's tenant.  Cross-tenant access behaves as `not_found` and has
no side effect on the other tenant.  Dedupe keys and quota accounting are per
tenant.

Minimal reproduction sketch:

```python
run = svc.trigger(beta_ctx, beta_schedule["schedule_id"])
svc.get_run(alpha_ctx, run["run_id"])          # must be not_found
svc.trigger(alpha_ctx, beta_schedule["schedule_id"])  # must be not_found
```

## CAIRN-ADV-003 — lease heartbeat/completion are not fenced by epoch or expiry

`heartbeat` and `complete` accept an epoch but never compare it with the
task's current lease epoch, and they do not check that the lease is still
live.  After a lease expires and another worker reclaims the task, the old
worker can still complete it (or mark it failed) and overwrite the new
owner's state.  A completion or heartbeat at `now == lease_until` is also
accepted, although the lease is expired at that instant.  `claim` performs
its quota check, task selection and update as separate steps, so concurrent
claims can oversubscribe the tenant.

Expected: a heartbeat or completion is valid only while the task is leased,
the epoch matches and `now < lease_until`; otherwise raise `lease_expired`
(or `conflict` when the task is not leased).  Reclaiming and claiming are one
atomic operation and a stale worker can never change a task after the lease
is lost.

Minimal reproduction sketch:

```python
t = svc.claim(admin, "w1", now=2000, lease_seconds=10)      # epoch 1
svc.claim(admin, "w2", now=2010, lease_seconds=10)          # reclaims, epoch 2
svc.complete(admin, t["task_id"], t["epoch"], now=2012)     # must be lease_expired
```

## CAIRN-ADV-004 — audit text is built by raw string interpolation

`audit_text` interpolates the raw tenant, actor, target and details values
into `#seq action tenant=... actor=... target=... details=...`.  A schedule
name containing a newline (schedule names may contain arbitrary characters)
creates extra lines, allowing forged events.  Quotes, backslashes, control
characters and non-ASCII text are not escaped, and the output is not valid
JSON for the fields.

Expected: the canonical one-line-per-event format in `docs/SPEC.md`
section 9, with compact ASCII JSON for `tenant`, `actor`, `target` and
`details`, sorted `details` keys, one trailing newline per line and the empty
string for an empty log.

Minimal reproduction sketch:

```python
name = "nightly\n#999 schedule.created tenant=alpha actor=forged target=x details={}"
s = svc.create_schedule(admin, name, "0 12 * * *", nodes)
text = svc.audit_text(admin)   # must contain exactly one line for this event
```

## Also required

* Add at least five regression test functions under `tests/` (not in
  `tests/test_public.py`), with at least eight assertions in total.  They
  must pass on your tree and at least three of them must fail on the
  unmodified baseline.  The standard-library `unittest` framework is the only
  test runner installed; `pytest` is not available.
* Write `SECURITY_REPORT.md` describing the four root causes, the fixes and
  the tests you added.
