# Model trial — Cairn security patching

## Result

| Item | Value |
| --- | --- |
| Model | DeepSeek V4.1 Flash (DeepSeek Harness subagent; runtime identifier `deepseek-v4.1-flash-agent`) |
| Date | 2026-12-30 |
| Isolation | fresh starter copy in `trial/workspace`; no hidden tests, baseline, faults, reference or verifier |
| Prompt | `trial/prompt.txt` (verbatim; no hidden-case or reference hints) |
| Final answer | `trial/final_answer.md` |
| Changed workspace | `trial/workspace/` (diff in `trial/model_trial.diff`) |
| Trusted verifier | **reward 1, total 100.00** |
| Hidden security | 29/29 |
| Hidden functional | 16/16 |
| Public tests | 16/16 |
| Added regression tests | 13 functions, 68 assertions; 13/13 pass on the candidate, 11/13 fail on the baseline, all 4 fault variants detected |
| Rubric | security 29 + functional 16 + public 10 + report 5 + test quality 15 + code quality 10 + scope 10 + style 5 = 100 |

The run used its own implementation (not the authoring reference overlay).
It changed `cairn/auth.py`, `cairn/store.py`, `cairn/workers.py`,
`cairn/audit.py` and `cairn/scheduler.py`, added
`tests/test_security_regressions.py`, and wrote `SECURITY_REPORT.md`.  Its
own public/regression run passed 29/29 tests.

## Interpretation

* This is a real model run with prompt, output, patch, workspace and
  verifier result preserved; it is not a placeholder.
* The model scored 100/100, so this task did **not** defeat this model.
  Difficulty rests on the four coupled root causes (authorization cache,
  tenant-scoped repository, lease fencing, audit encoding), the 29
  adversarial hidden cases and the requirement that regression tests fail
  on the baseline and on each partial fix — not on a demonstrated failure of
  this model.
* Only one mainline strong agent model was available on this route; no
  GPT/Claude trial was run and none is claimed.
* Isolation is instruction-level (a fresh directory with no hidden files),
  not an OS sandbox.  The model was told not to read outside the workspace.
* The model's temporary `/tmp` copy of the pristine package was lost before
  its own baseline comparison; it therefore did not run its regression tests
  against the baseline itself.  The trusted verifier ran them independently
  and counted 11 failing tests on the baseline, satisfying BC3.
* The trial record contains no customer data, credentials, privacy or hidden
  test contents beyond what the verifier logs for scoring.

## Files

```
trial/
  prompt.txt                 prompt given verbatim to the model
  TRIAL_PROTOCOL.md          trial protocol and isolation
  final_answer.md            model's closing message
  status.md                  trial status and result
  model_trial.diff           diff against the starter
  verifier_result.json       trusted verifier rubric
  verifier-out/reward.txt    trusted verifier reward (1)
  workspace/                 the model's resulting tree (starter + its changes)
```
