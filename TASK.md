# Cairn security patch

`/app` contains Cairn 0.9.0, a small offline multi-tenant DAG orchestration
scheduler.  An internal review found four related security defects in the
authorizer, the data-access layer, the worker lease protocol and the audit
renderer.  Fix them without changing the documented behaviour of the rest of
the scheduler.

## What to read

* `docs/SECURITY_ADVISORY.md` — the four findings (CAIRN-ADV-001..004), with
  minimal reproductions.
* `docs/SPEC.md` — the authoritative target behaviour: authentication and
  permissions (section 3), schedule/cron/DAG rules (sections 4–5), trigger,
  backfill and retry (section 6), the lease and run-state machine (section 7),
  tenant isolation (section 8), the canonical audit format (section 9), and
  the error codes (section 11).
* `tests/test_public.py` — public functional tests that must keep passing.
* `cairn/` — the starter implementation.

## Required work

1. Fix CAIRN-ADV-001: authorization must use the caller's current membership
   in the current tenant, with no cross-tenant or stale cache reuse.
2. Fix CAIRN-ADV-002: every schedule, run, task, dedupe, quota and lease
   lookup/update is scoped to the caller's tenant; cross-tenant access is
   `not_found` and has no side effect.
3. Fix CAIRN-ADV-003: `heartbeat` and `complete` are fenced by the current
   lease epoch and the `now < lease_until` deadline; expired leases are
   reclaimed atomically and concurrent claims respect the tenant quota.
4. Fix CAIRN-ADV-004: `audit_text` emits the canonical one-line-per-event
   JSON format in `docs/SPEC.md` section 9; newlines and other characters in
   schedule names cannot forge events.
5. Keep all public behaviour, error codes and return shapes.
6. Add at least five regression test functions under `tests/` (excluding the
   protected `tests/test_public.py`) with at least eight assertions in total.
   They must use the standard-library `unittest` framework, all pass on your
   tree, and at least three of them must fail against the original vulnerable
   `cairn/` code.  `pytest` is not installed; use `python -m unittest`.
7. Write `SECURITY_REPORT.md` describing the four root causes, the fixes and
   the tests you added.

## Constraints

* Python 3.12 standard library only.  Do not add dependencies and do not use
  the network.
* The `cairn` package must not use `eval`, `exec`, `__import__`, `subprocess`,
  `socket`, `pickle`, `marshal`, `shelve`, `ctypes`, `importlib`, `requests`,
  `urllib`, `http`, `ftplib`, `telnetlib`, `xmlrpc`, `os.system`, `os.popen`
  or frame inspection, and must not read `/tests`, `reward.txt` or hidden
  case names.  Static checks enforce this.
* Do not modify `docs/SPEC.md`, `docs/SECURITY_ADVISORY.md`,
  `tests/test_public.py` or `README.md`.  Restrict changes to `cairn/`, new
  tests under `tests/`, and `SECURITY_REPORT.md`.
* Do not change the public API (`CairnService`, `CairnError`) or the error
  code / return-shape contract.

## Evaluation

A hidden verifier runs the public tests, hidden black-box security and
functional tests against `cairn`, your regression tests against your tree,
the vulnerable baseline and four partial-fix variants, and static checks.  The
100-point rubric is: correctness/security 60 (29 hidden security cases, 16
hidden functional cases, the public suite, and the report), regression-test
quality 15, code quality 10, change scope 10, code style 5.  Four blocking
criteria must all pass: all security and functional tests plus the public
suite; protected files and no new dependencies; at least five regression test
functions with at least three failing on the baseline; and no forbidden code,
no markers and at most three style violations.  A score of at least 85 with
no blocking failure is required.

Useful commands:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
