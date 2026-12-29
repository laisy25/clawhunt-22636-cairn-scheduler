# Trial status — completed

* Model / route: DeepSeek Harness subagent; runtime model identifier
  `deepseek-v4.1-flash-agent`.
* Date: 2026-12-30.
* Isolation: a fresh copy of the starter in `trial/workspace`, with no hidden
  tests, baseline copy, fault variants, verifier or reference overlay.
* Outcome: the model completed the four fixes and the required deliverables.
  It modified `cairn/auth.py`, `cairn/store.py`, `cairn/workers.py`,
  `cairn/audit.py` and `cairn/scheduler.py`; added
  `tests/test_security_regressions.py` (13 test functions, 68 assertions);
  and wrote `SECURITY_REPORT.md`.
* Model-visible checks: 29 tests passed (16 public + 13 regression).
* Trusted verifier result: **reward 1, total 100.00**; 29/29 security,
  16/16 functional, 16/16 public; test quality 15/15 with 11 of 13 added
  tests failing on the baseline and all 4 fault variants detected.
* The model was not given the authoring reference solution or the hidden
  cases.  The fact that the run scored 100 means this task did not defeat
  this model; the expert label rests on the four coupled root causes and the
  29 adversarial hidden cases, not on a demonstrated model failure.
