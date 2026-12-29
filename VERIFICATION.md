# Build and verification record

## Environment

* Host: WSL Ubuntu; rootless Docker 29.1.3; Harbor 0.31.0.
* Task image: `python:3.12-slim-bookworm` pinned by digest
  `sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`.
* Build is offline: the base image already contains Python 3.12; the
  Dockerfile runs no package manager and installs nothing.
* Runtime: `environment/docker-compose.yaml` sets
  `services.main.network_mode: none` and `build.network: none`.  Both Harbor
  runs reported only `lo` in `/sys/class/net`.
* Tests use only the Python standard library (`unittest`); `pytest` is not
  installed or required.

## Public suite

The baseline repository contains 16 public conformance tests.  They all pass
on the baseline and on the reference:

```
python3 -m unittest discover -s tests -p "test_*.py"
```

## Trusted verifier

The verifier contains 29 hidden security cases, 16 hidden functional cases,
the protected public suite, four fault variants, static quality/style checks
and the added-test harness.  It writes `/logs/verifier/rubric.json` and
`/logs/verifier/reward.txt`.

Local run against the reference overlay:

```
reward=1 total=100.00 security=29/29 functional=16/16 public=16/16
```

Local run against the unmodified baseline:

```
reward=0 total=53.00 security=2/29 functional=16/16 public=16/16
```

Reference regression tests: 9 functions, 39 assertions, all pass, 9/9 fail on
the baseline, and all four fault variants are detected.

## Harbor oracle

Command:

```bash
harbor run -p harbor -a oracle -o evidence/harbor-oracle --yes
```

Result: **reward 1.0**, rubric **100.00**, 29/29 security, 16/16 functional,
16/16 public; runtime about 1m 11s.  Raw artefact:
`evidence/harbor-oracle/oracle-cairn/harbor__jz5hcyD/`.

## Harbor nop

Command:

```bash
harbor run -p harbor -a nop -o evidence/harbor-nop --yes
```

Result: **reward 0.0**, rubric **53.00**, 2/29 security, 0/15 test quality;
runtime about 52s.  Raw artefact:
`evidence/harbor-nop/nop-cairn/harbor__qvLJvaq/`.

The unmodified baseline passes the public suite but fails BC1 and BC3, so the
verifier does not reward the starting repository.

## Calibration

Each variant is the reference tree with one property changed.  All reward
zeros are intentional and are caused by the named blocking criterion.

| Variant | Total | reward | Blocking |
| --- | ---: | ---: | --- |
| reference | 100.00 | 1 | none |
| baseline | 53.00 | 0 | BC1, BC3 |
| fault_auth | 91.00 | 0 | BC1 |
| fault_scope | 82.00 | 0 | BC1 |
| fault_lease | 88.00 | 0 | BC1 |
| fault_audit | 92.00 | 0 | BC1 |
| weak_tests | 90.00 | 0 | BC3 |
| scope_violation | 90.00 | 0 | BC2 |
| style_violation | 95.00 | 0 | BC4 |

Raw rubrics are under `evidence/calibration/<name>/rubric.json`.

## Model trial

`trial/` is one real DeepSeek V4.1 Flash agent run (DeepSeek Harness
subagent, runtime identifier `deepseek-v4.1-flash-agent`) on a fresh starter
copy with no hidden tests, baseline copy, reference overlay or verifier.  The
prompt, final answer, resulting workspace, diff and trusted verifier result
are recorded there and summarised in `MODEL_TRIAL.md`.

The trial is a real model output, not a placeholder.  The model was not given
the authoring reference solution or the hidden cases.  Trusted verifier
result: **reward 1, total 100.00**, 29/29 security, 16/16 functional, 16/16
public; 13 regression test functions / 68 assertions; 11 of 13 fail on the
baseline; all four fault variants detected.  The model used its own patch
(changed five `cairn` modules), not the authoring reference overlay.  It
scored 100, so this task did not defeat this model; the expert label rests on
the four coupled root causes and the 29 adversarial hidden cases.  Only one
mainline strong agent model was available on this route.
