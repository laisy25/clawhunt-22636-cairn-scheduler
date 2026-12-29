# Model-trial protocol

* Agent: DeepSeek Harness subagent on the route available to this order.
* Runtime model identifier: `deepseek-v4.1-flash-agent`.
* Workspace: `trial/workspace/`, a fresh copy of
  `harbor/environment/workspace/` only.  It contains the starter package,
  `docs/SPEC.md`, `docs/SECURITY_ADVISORY.md`, `README.md` and the public
  tests.  It contains no hidden cases, baseline copy, fault variant or
  reference overlay.
* Prompt: `trial/prompt.txt`, given verbatim to the subagent.  It tells the
  model to work only in the workspace, not to read `/tests` or any other
  project directory, not to use the network, and that it may keep a temporary
  pristine copy of `cairn/` to check that its regression tests fail on the
  original code.  It does not reveal the hidden cases, the reference patch or
  the verifier internals.
* The model was asked to fix CAIRN-ADV-001..004, add at least five regression
  test functions with at least eight assertions, and write
  `SECURITY_REPORT.md`.
* After the run completed, the resulting workspace was graded with the same
  trusted verifier used for Harbor (`run_verifier.py`, 29 security + 16
  functional + 16 public cases, four fault variants).  The raw rubric is
  `trial/verifier_result.json`; the changed workspace is
  `trial/workspace/`; the final answer is `trial/final_answer.md`; the diff
  against the starter is `trial/model_trial.diff`.

No hidden-test content, reference overlay or verifier was shown to the
model.  The run is a real model output, not a placeholder.
