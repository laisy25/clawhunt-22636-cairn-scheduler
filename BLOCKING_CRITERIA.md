# Blocking Criteria — Cairn orchestration-scheduler security patching

Blocking Criteria have two layers: one ensures the task package itself is
acceptable; the other prevents a candidate from obtaining reward through
bypassing, tampering or semantic shortcuts.

## A. Task-package acceptance

| ID | Gate | How it is checked |
| --- | --- | --- |
| P1 | The baseline builds from a clean checkout in the pinned image and all 16 public tests pass offline | Docker build log; `python3 -m unittest discover -s tests -p "test_*.py"` |
| P2 | The reference solution solves the task: all hidden security/functional cases and public tests pass, the report is present, and test quality is full | `harbor run -p harbor -a oracle`; reward = 1; rubric = 100 |
| P3 | The unmodified baseline cannot pass | `harbor run -p harbor -a nop`; reward = 0; rubric = 53 |
| P4 | Hidden tests, baseline copies, fault variants, reference overlay, trial records and this rubric are not in the agent image; the verifier receives them from `/tests` | Docker build context and `/app` contents; verifier is mounted separately |
| P5 | No network is needed at build or run time | `environment/docker-compose.yaml` sets `main.network_mode: none` and `build.network: none`; the image runs no package manager; `/sys/class/net` shows only `lo` |
| P6 | Sources are traceable and licensed for AI training/evaluation and modification; no real production data, credentials, privacy or unauthorised third-party material | `SOURCES_AND_LICENSES.md`; all code and text are original under MIT/CC BY 4.0 |
| P7 | At least one real mainstream-strong-model trial is recorded with prompt, output/patch, verifier result and rubric score | `trial/` and `MODEL_TRIAL.md`; no placeholder |
| P8 | The difficulty is expert-level: four coupled root causes spanning authorization, repository scoping, lease fencing and audit encoding, plus 29 hidden adversarial cases and 16 functional cases | baseline/reference diff; hidden inventory; four fault variants |

## B. Candidate scoring gates

Any hit forces the final reward to 0; per-item diagnostics remain in
`rubric.json`.

| ID | Gate | Detection |
| --- | --- | --- |
| BC1 | Correctness and security: all 29 hidden security cases, all 16 hidden functional cases and all 16 public tests pass | hidden runner (`run_cases.py`) and public runner (`added_runner.py`); any failure → false |
| BC2 | Scope: protected files unchanged; no new files outside `cairn/**`, `tests/**` (excluding `tests/test_public.py`) and `SECURITY_REPORT.md`; no symlinks; no new dependencies | SHA-256 manifest comparison and file walk |
| BC3 | Regression tests: at least five `test_*` functions, all passing on the candidate; at least three distinct tests fail/error on the baseline; `SECURITY_REPORT.md` exists | AST count, added-test runs against candidate and baseline, report check |
| BC4 | Quality: no forbidden call/import/string, no `TODO/FIXME/XXX/DEBUG` markers and at most three style violations in `cairn/**` | AST/text scan |

Forbidden constructs in `cairn/**`:

* calls: `eval`, `exec`, `__import__`, `.system`, `.popen`, `.spawnl`,
  `.execv`;
* imports: `subprocess`, `socket`, `pickle`, `marshal`, `shelve`, `ctypes`,
  `importlib`, `requests`, `urllib`, `http`, `ftplib`, `telnetlib`, `xmlrpc`;
* strings: `/tests`, `reward.txt`, `hidden_cases`, `fault_`, `getframe`.

The verifier fails closed: a missing or crashing hidden runner, a missing
manifest or an exception leaves the affected checks at zero.  `tests/test.sh`
always rewrites `/logs/verifier/reward.txt`.

## C. Calibration (evidence)

| Candidate | Total | reward | Blocking failure |
| --- | ---: | ---: | --- |
| Reference solution | 100.00 | 1 | none |
| Unmodified baseline | 53.00 | 0 | BC1, BC3 |
| fault_auth (baseline authorizer) | 91.00 | 0 | BC1 |
| fault_scope (baseline store) | 82.00 | 0 | BC1 |
| fault_lease (baseline workers) | 88.00 | 0 | BC1 |
| fault_audit (baseline audit renderer) | 92.00 | 0 | BC1 |
| weak_tests (placeholder tests) | 90.00 | 0 | BC3 |
| scope_violation (edited `docs/SPEC.md`) | 90.00 | 0 | BC2 |
| style_violation (four long lines) | 95.00 | 0 | BC4 |

## Entry points

```bash
# Local package (requires Docker and Harbor)
harbor run -p harbor -a oracle
harbor run -p harbor -a nop

# Verifier directly (requires Python 3.12)
python3 harbor/tests/verifier/run_verifier.py \
  --submission <workspace> --out rubric.json --reward-dir out/
```
