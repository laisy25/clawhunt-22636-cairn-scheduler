# Evidence index

All evidence was produced on 2026-12-30 with Harbor 0.31.0, rootless Docker
29.1.3 and the pinned image
`python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`.

| Path | Produced by | Result |
| --- | --- | --- |
| `harbor-oracle/oracle-cairn/` | `harbor run -p harbor -a oracle` | reward 1, rubric 100.00, 29/29 security, 16/16 functional, 16/16 public |
| `harbor-nop/nop-cairn/` | `harbor run -p harbor -a nop` | reward 0, rubric 53.00, 2/29 security, 0/15 test quality |
| `calibration/reference/` | `run_verifier.py` on the reference overlay | 100.00, reward 1 |
| `calibration/fault_auth/` | baseline authorizer in a reference tree | 91.00, reward 0, BC1 |
| `calibration/fault_scope/` | baseline store in a reference tree | 82.00, reward 0, BC1 |
| `calibration/fault_lease/` | baseline workers in a reference tree | 88.00, reward 0, BC1 |
| `calibration/fault_audit/` | baseline audit renderer in a reference tree | 92.00, reward 0, BC1 |
| `calibration/weak_tests/` | reference with placeholder regression tests | 90.00, reward 0, BC3 |
| `calibration/scope_violation/` | reference with edited `docs/SPEC.md` | 90.00, reward 0, BC2 |
| `calibration/style_violation/` | reference with four long lines | 95.00, reward 0, BC4 |
| `../trial/` | DeepSeek V4.1 Flash agent trial | see `MODEL_TRIAL.md` |

Both Harbor runs wrote `network-interfaces.txt` containing only `lo`, and
`reward.txt` was rewritten by `tests/test.sh` to `1` (oracle) and `0` (nop).
The baseline is not rewarded and every partial-fix or calibration variant is
rejected by the intended blocking criterion.

Each calibration directory contains `rubric.json` and `reward.txt`.  The
Harbor job directories contain the full job/trial logs, config, verifier
output and reward file.
