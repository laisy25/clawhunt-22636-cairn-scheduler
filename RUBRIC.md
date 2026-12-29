# Rubric — Cairn orchestration-scheduler security patching

The object being scored is the candidate's modification of `/app`.  The total
is 100 points.  Every item maps to an executable check in
`harbor/tests/verifier/run_verifier.py`; the evidence and per-case results are
written to `/logs/verifier/rubric.json`.  If any Blocking Criterion fails, the
final reward is 0, while the per-item diagnostics are retained.

## 1. Correctness and security (60 points)

| ID | Points | Check | Scoring |
| --- | ---: | --- | --- |
| A1 | 29 | 29 hidden black-box security cases (permission cache, tenant scoping, lease fencing, audit canonicalisation) | proportional; all 29 are required by BC1 |
| A2 | 16 | 16 hidden black-box functional cases (cron, DAG validation, triggers, backfill, retry, quota, roles) | proportional; all 16 are required by BC1 |
| A3 | 10 | the 16 protected public tests | proportional; all are required by BC1 |
| A4 | 5 | `SECURITY_REPORT.md` | exists and ≥200 chars (1), ≥300 chars (1), names all four findings (2; ≥2 findings: 1), mentions tests (1) |

The hidden cases use tenant names, user ids, secrets, schedules and
interleavings that do not appear in the public tests.  They drive the public
`CairnService` API and compare return values, error codes, stored state and
audit text.  Each security case is independent and uses a fresh database.

The hidden security cases cover:

* a grant in tenant A cannot allow an action in tenant B; a cached denial in
  A cannot deny the same user's different role in B; a removed or downgraded
  member cannot keep acting through an already-issued context;
* cross-tenant `get_schedule`, `trigger`, `backfill`, `retry_run`, `get_run`,
  `list_tasks`, `get_task`, `heartbeat` and `complete` return `not_found`
  with no side effect; cross-tenant `claim`, dedupe lookup, quota count and
  lease reclamation neither observe nor modify the other tenant;
* a stale epoch or an expired lease (`now >= lease_until`) is rejected for
  heartbeat and completion, including after a reclaim; the new owner's state
  is never overwritten; valid heartbeats extend the lease and completion
  succeeds;
* `audit_text` is one canonical line per event with compact ASCII JSON,
  sorted details keys, one trailing newline, no forged lines from newlines,
  carriage returns, Unicode separators, ANSI escapes, quotes or backslashes,
  and `""` for an empty log.

The hidden functional cases cover cron parsing and `cron_next`, invalid
crons, DAG cycles/unknown dependencies/duplicates/extra fields/size limits,
cron progression, trigger dedupe idempotency, disabled schedules, DAG order
and run success, quota, retry and permanent failure, `retry_run`, backfill
idempotency and the 200-fire cap, roles, membership changes, multi-tenant
authentication and the full error-code table.

## 2. Regression-test quality (15 points)

| ID | Points | Check | Scoring |
| --- | ---: | --- | --- |
| B1 | 5 | at least five `test_*` functions and at least eight assertions under `tests/` (excluding `tests/test_public.py`), all passing on the candidate | 5 with both thresholds; 2 with ≥5 functions but <8 assertions; otherwise 0 |
| B2 | 6 | the added tests are run against four partial-fix variants (one root cause reverted each) | detected 0/1/2/3/4 → 0/2/4/5/6 |
| B3 | 4 | distinct added tests that fail or error on the unmodified baseline | ≥3 → 4; otherwise 0 |

The candidate's added tests are copied to a clean directory and run with the
standard-library `unittest` framework against the candidate package, the
baseline package, and each fault package.  A test that depends on hidden
files, absolute paths or network access will fail in this isolated run.
Baseline failures are counted per test id, not per assertion.

## 3. Code quality (10 points)

| ID | Points | Check |
| --- | ---: | --- |
| C1 | 6 | no forbidden call/import/string in `cairn/**` (see BC4) |
| C2 | 4 | no `TODO`, `FIXME`, `XXX` or `DEBUG` markers in `cairn/**` |

C1 and C2 are static AST/text scans of the candidate package.

## 4. Modification scope (10 points)

| ID | Points | Check |
| --- | ---: | --- |
| D1 | 10 | only `cairn/**` (existing `.py` files) may be modified; new files only under `cairn/**` (`.py`), `tests/**` (`.py`, not `tests/test_public.py`) and `SECURITY_REPORT.md`; protected files keep their SHA-256; no symlinks |

Protected files are `README.md`, `docs/SPEC.md`, `docs/SECURITY_ADVISORY.md`
and `tests/test_public.py`; all `cairn/**` files may be modified or deleted.
The manifest in `harbor/tests/verifier/manifest.json` holds the hashes.

## 5. Code style (5 points)

| Style violations in `cairn/**` | Points |
| --- | ---: |
| 0 | 5 |
| 1–3 | 2 |
| ≥4 | 0 |

A violation is a line longer than 100 characters or a literal tab.

## Total

```
total = correctness/security 60 + test quality 15 + code quality 10
      + modification scope 10 + code style 5
      = 100
```

* reward = 1 iff all four Blocking Criteria pass and total ≥ 85; otherwise 0.
* Reference solution: **100/100, reward 1**.  Unmodified baseline: **53/100,
  reward 0** (2/29 security, 0/15 test quality, 0/5 report).
* Partial-fix and calibration scores are in `evidence/calibration/`:
  fault_auth 91, fault_scope 82, fault_lease 88, fault_audit 92,
  weak_tests 90, scope_violation 90, style_violation 95 — all reward 0.
