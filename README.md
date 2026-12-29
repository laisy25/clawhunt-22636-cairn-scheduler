# Cairn — orchestration-scheduler security-patching task (Harbor 1.4)

An expert **Security Patching** task for the **orchestration scheduler**
domain, built for ClawHunt order #22636.  Cairn is a small multi-tenant DAG
scheduler.  The solver must fix four coupled root causes without breaking
the public contract: a permission cache that mixes tenants and ignores
membership changes; schedule/run/task/dedupe/quota/lease lookups that ignore
the tenant; heartbeat/completion that are not fenced by lease epoch or expiry
plus a non-atomic claim; and an audit renderer that interpolates raw values
instead of the canonical JSON line format.

This repository is the complete task package plus verification evidence.  It
is synthetic, original and licensed MIT / CC BY 4.0; it is not a real CVE or
a real production system.

## Verified at bid stage

| Check | Result | Raw artefact |
| --- | --- | --- |
| Harbor oracle (reference solution) | **reward 1.0**, rubric **100.00/100**, all 29 hidden security + 16 functional + 16 public cases pass | `evidence/harbor-oracle/` |
| Harbor nop (unmodified vulnerable starter) | **reward 0.0**, rubric **53.00/100**, 2/29 security, 0/15 test quality | `evidence/harbor-nop/` |
| Runtime network isolation | only `lo` in `/sys/class/net` in both runs | `evidence/*/verifier/network-interfaces.txt` |
| Local verifier against the reference overlay | **100.00**, reward 1 | `evidence/calibration/reference/` |
| Local verifier against the baseline | **53.00**, reward 0 | `evidence/calibration/` table below |
| Four partial-fix variants | 91 / 82 / 88 / 92, all reward 0 (BC1) | `evidence/calibration/fault_*/` |
| Calibration: weak tests / scope / style | 90 / 90 / 95, all reward 0 (BC3/BC2/BC4) | `evidence/calibration/` |
| Model trial (DeepSeek V4.1 Flash agent) | **100.00**, reward 1; 13 tests, 68 assertions, 11/13 fail on baseline, 4/4 faults detected | `trial/`, `MODEL_TRIAL.md` |

Harbor 0.31.0, Docker 29.1.3, image
`python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`.
The verifier holds 29 hidden security cases, 16 hidden functional cases and
four fault variants; the agent image contains no hidden tests, baseline copy,
fault variant or reference overlay.

## Acceptance mapping (client's four criteria)

1. **A complete task** — `harbor/instruction.md`, `harbor/task.toml`,
   `harbor/environment/` (offline Dockerfile, compose with
   `network_mode: none` and `build.network: none`), `harbor/solution/`
   (reference patch, `solve.sh`, nine regression tests, report),
   `RUBRIC.md`, `BLOCKING_CRITERIA.md`.
2. **Executable rubric covering the four required dimensions** — 100 points:
   correctness/security 60 (29 hidden security, 16 hidden functional, 16
   public, report), **test quality 15**, **code quality 10**,
   **modification scope 10**, **code style 5**; four blocking criteria; every
   point is computed by `harbor/tests/verifier/run_verifier.py`.
3. **At least one strong-model trial** — DeepSeek V4.1 Flash agent, isolated
   subagent on the starter only, graded with the same hidden verifier; raw
   prompt, final answer, workspace/diff and rubric score are preserved.
4. **Sources and licenses** — `SOURCES_AND_LICENSES.md`, `LICENSE` (MIT),
   `LICENSE-DOCS.md` (CC BY 4.0); no third-party code or data; base image
   pinned by digest.

## What the task tests

* Multi-tenant authorization: current membership, per-tenant cache keys,
  immediate revocation and no cross-tenant denial leakage.
* Repository-level tenant scoping across reads, triggers, backfill, retry,
  dedupe, quota, lease reclamation, claim, heartbeat and completion.
* Lease fencing: epoch comparison, `now < lease_until` boundary, atomic
  reclaim/claim and quota accounting under `BEGIN IMMEDIATE`.
* Safe audit encoding: compact ASCII JSON, sorted keys, one line per event,
  injection-proof rendering for arbitrary schedule names.
* Minimal-scope maintenance: cron/DAG/task/run semantics, error codes,
  public tests, regression tests that actually fail on the vulnerable
  baseline and on each partial fix.

## Repository map

```
harbor/                 runnable Harbor task (schema 1.4)
  task.toml, instruction.md
  environment/          Dockerfile, docker-compose.yaml, workspace/ starter
    workspace/          cairn/, docs/SPEC.md, docs/SECURITY_ADVISORY.md,
                        tests/test_public.py, README.md
  solution/             auth.py, store.py, workers.py, audit.py, solve.sh,
                        tests/test_security_regression.py, SECURITY_REPORT.md
  tests/                test.sh + verifier/ (run_verifier.py, run_cases.py,
                        added_runner.py, hidden_cases.py, baseline/, faults/,
                        manifest.json)
RUBRIC.md               executable 100-point rubric
BLOCKING_CRITERIA.md    BC1..BC4, package gates, calibration
TASK.md                 readable copy of the task text
SOURCES_AND_LICENSES.md provenance and grants
MODEL_TRIAL.md          model-trial summary (raw files under trial/)
VERIFICATION.md         build, Harbor oracle/nop, local verification
evidence/               Harbor oracle/nop raw results and calibration rubrics
trial/                  isolated model-trial workspace, prompt, protocol
scripts/                manifest and verification helpers
```

## Reproduce

```bash
# Harbor (Docker): reference and baseline
harbor run -p harbor -a oracle -o evidence/harbor-oracle --yes
harbor run -p harbor -a nop    -o evidence/harbor-nop    --yes

# verifier directly (Linux or Windows, Python 3.12)
python3 harbor/tests/verifier/run_verifier.py \
  --submission harbor/environment/workspace --out baseline.json --reward-dir out/
```

Apply the reference solution to a copy of the starter:

```bash
cp -r harbor/environment/workspace /tmp/cairn-ref
cp harbor/solution/cairn/*.py /tmp/cairn-ref/cairn/
cp harbor/solution/tests/test_security_regression.py /tmp/cairn-ref/tests/
cp harbor/solution/SECURITY_REPORT.md /tmp/cairn-ref/
python3 harbor/tests/verifier/run_verifier.py \
  --submission /tmp/cairn-ref --out ref.json --reward-dir out/
```

## Related public work

* RILL stream-processing security-patching task package (Harbor 1.4):
  <https://github.com/laisy25/clawhunt-23194-rill-security> — public
  security-patching package with oracle/nop evidence and a model trial;
  cited for method and layout reference only; no domain code reused.
* Vigil concurrency-runtime security-patching task:
  <https://github.com/laisy25/clawhunt-23180-vigil-runtime> — public
  five-root-cause package with injected faults and a model trial; method and
  layout reference only.
* Sable capability-sandbox security-patching task:
  <https://github.com/laisy25/clawhunt-22836-sable-sandbox> — public
  compiler/interpreter security-patching package; method and layout reference
  only.
* TernVM performance-optimization task:
  <https://github.com/laisy25/clawhunt-23244-ternvm> — public Harbor task
  with oracle/nop evidence and a model trial; method and layout reference
  only.

These are related public artefacts, not an acceptance record for this order.
The Harbor layout and verifier/document structure adapt the team's earlier
MIT-licensed packages; their domain code and tests are not reused.

## Limitations

* One task (the order is one item); no second engine or second task.
* One model trial (DeepSeek V4.1 Flash agent); no GPT/Claude trial was
  available.  Isolation is instruction-level, not an OS sandbox.  See
  `MODEL_TRIAL.md` for the score and its interpretation.
* Cairn is synthetic.  The four findings mimic real defect classes but are
  not assigned CVE identifiers and do not claim real-world impact.
* Command execution, sandboxing of task commands and network egress are out
  of scope: commands are opaque strings and the scheduler never runs them.
* The quota race is addressed by `BEGIN IMMEDIATE`; the verifier does not
  attempt a timing-based race, it checks the single-threaded lease/fence
  contract and the atomic claim implementation.  A hostile process writing
  to the SQLite file directly is out of scope.
* The public repository contains hidden tests and the reference solution so
  the buyer can audit the package.  If a private evaluation set is needed,
  split the verifier/reference into a private repository at delivery.
