# Cairn 0.9.0 security report

This report describes the fixes for CAIRN-ADV-001 through CAIRN-ADV-004.
The authoritative target behaviour is `docs/SPEC.md`; the public API, error
codes, return shapes and `bootstrap_*` setup functions are unchanged.

## CAIRN-ADV-001 — permission cache mixes tenants and ignores membership changes

**Root cause.** `Authorizer.authorize` cached decisions under `(user, action)`
only.  A successful decision for one tenant was reused in another tenant, a
denial in one tenant blocked the same action in another, and a cached entry
survived role reductions or membership removal because the current membership
was never consulted after a hit.

**Fix.** `authorize` now resolves the caller's current membership from the
store on every request.  The cache key includes user, tenant, the freshly
looked-up role and action; a removed membership is rejected before the cache
is consulted.  A role change therefore produces a different cache key, and
tenants cannot share decisions.

## CAIRN-ADV-002 — missing tenant scoping

**Root cause.** The data-access layer selected schedules, runs and tasks by
global id, and dedupe lookup, ready-task selection, active-lease counting,
lease reclamation and the related writes ignored `tenant_id`.  A caller could
read or mutate another tenant's objects, reuse another tenant's dedupe key,
have another tenant's lease consume its quota, or reclaim another tenant's
leases.

**Fix.** Every tenant-owned query and update now includes `tenant_id`:
`get_schedule`, `get_run`, `get_task`, `list_tasks`, `find_run_by_dedupe`,
`list_ready_tasks` (including dependency checks), `count_active_leases`,
`reclaim_expired`, `claim_task`, `set_run_running`, `update_heartbeat` and the
task/run transition helpers.  Cross-tenant operations now behave as if the
object did not exist (`not_found`) and leave the other tenant untouched.
`list_runs` also validates an explicit `schedule_id` inside the caller's
tenant.  Dedupe keys and quota accounting are consequently per tenant, and the
trigger dedupe check now runs inside the creating transaction.

## CAIRN-ADV-003 — lease fencing and atomic claim

**Root cause.** `heartbeat` and `complete` accepted an epoch without comparing
it to the task's current epoch and without checking that `now < lease_until`,
so a stale worker could overwrite a reclaimed task.  The `claim` operation
performed reclamation, quota counting, selection and update in separate
steps, allowing concurrent claims to oversubscribe.

**Fix.** `heartbeat` and `complete` run inside a transaction, re-read the
task, and reject a non-leased task with `conflict`.  A mismatched epoch, a
missing expiry or `now >= lease_until` raises `lease_expired`; the heartbeat
update itself is also conditional on the same tenant, status, epoch and
liveness, so a lost lease cannot be revived.  `claim` performs reclamation,
quota counting, ready-task selection, the lease update, the run-state update
and the audit insert in one transaction (`BEGIN IMMEDIATE` plus the store
lock), making reclamation and claiming atomic.

## CAIRN-ADV-004 — raw audit interpolation

**Root cause.** `Audit.render` built each line with raw string interpolation of
tenant, actor, target and details.  A schedule name containing a newline could
forge extra events, and quotes, backslashes, control characters and non-ASCII
text were not escaped or JSON encoded.

**Fix.** Each field is rendered with compact, ASCII-only JSON
(`json.dumps(..., ensure_ascii=True, sort_keys=True, separators=(",", ":"))`).
The details object is decoded and re-encoded canonically with sorted keys.
`audit_text` passes the structured events to the renderer.  Output remains
exactly one, newline-terminated line per event, and an empty log renders as
the empty string.

## Regression tests added

All tests are in `tests/test_security_regressions.py` and use only the
standard-library `unittest` framework.  They are separate from
`tests/test_public.py`, which was not modified.

* `test_permission_cache_does_not_mix_tenants` — CAIRN-ADV-001 grant and
  denial isolation across tenants.
* `test_permission_cache_reflects_membership_changes` — role downgrade and
  membership removal take effect for an existing context.
* `test_cross_tenant_reads_behave_as_not_found` — schedule, run and task reads
  plus cross-tenant trigger.
* `test_dedupe_keys_are_scoped_per_tenant` — identical dedupe keys create
  separate runs per tenant.
* `test_quota_accounting_is_scoped_per_tenant` — another tenant's active lease
  does not consume the caller's quota.
* `test_reclaiming_expired_leases_is_scoped_per_tenant` — a beta claim does not
  reclaim alpha's expired lease.
* `test_stale_epoch_cannot_heartbeat_or_complete` — stale epoch is fenced.
* `test_lease_is_expired_exactly_at_lease_until` — `now == lease_until` is
  expired.
* `test_reclaimed_lease_cannot_be_completed_by_stale_worker` — the previous
  worker cannot fail a reclaimed task.
* `test_audit_text_cannot_be_forged_with_newlines`,
  `test_audit_text_escapes_unicode_and_control_characters`,
  `test_audit_text_empty_log_is_empty_string` and
  `test_audit_text_details_keys_are_sorted_and_compact` — canonical audit
  rendering and injection resistance.

The suite has far more than the required five test functions and eight
assertions; the tests for the permission cache, tenant scoping, lease fencing
and audit injection fail on the unpatched starter behaviour.

## Verification

Run from the workspace through WSL:

```
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

The public and regression suites both pass on the patched tree.  No new
dependencies were added; the package uses only the Python 3.12 standard
library.
