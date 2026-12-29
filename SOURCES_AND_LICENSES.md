# Sources, licenses and authorization

## 1. Original material

Everything in this task package was written for ClawHunt order #22636.  No
scheduler code, data, hidden case, test or domain prose was copied from the
customer, another order's domain, or a third party.  The package does not
reproduce an upstream repository or a real CVE; Cairn is a synthetic
multi-tenant scheduler whose four defect classes mirror real bug families.

| Material | Origin | License |
| --- | --- | --- |
| Cairn baseline (`harbor/environment/workspace/cairn/**`) | Original Python 3.12 standard-library code written for this order | MIT |
| Public tests (`tests/test_public.py`) | Original tests written for this order | MIT |
| `docs/SPEC.md`, `docs/SECURITY_ADVISORY.md`, `README.md` | Original prose written for this order | CC BY 4.0 |
| Reference overlay (`harbor/solution/**`) | Original fixes, regression tests and report written for this order | MIT |
| Hidden verifier, hidden cases, baseline/fault copies and manifest (`harbor/tests/verifier/**`) | Original code written for this order; baseline/fault copies are copies of the original baseline | MIT |
| `RUBRIC.md`, `BLOCKING_CRITERIA.md`, this file, `TASK.md`, `VERIFICATION.md`, `MODEL_TRIAL.md`, `TRIAL_PROTOCOL.md` | Original prose written for this order | CC BY 4.0 |
| Model-trial prompt, output, patch, transcript and verifier result (`trial/**`) | The DeepSeek model's own output, plus original harness text | CC BY 4.0 / CC0 for the recorded output |

The MIT license permits copying, modification, redistribution, sublicensing
and use without a field-of-use restriction, so it covers use for AI model
training, fine-tuning, evaluation and further modification and distribution.
The CC BY 4.0 license on the prose likewise permits training, evaluation and
derivative works with attribution.  No third-party permission is needed
because no third-party material is included.

The Harbor repository layout, the verifier orchestration pattern and the
document structure are adapted from the team's earlier public MIT-licensed
task packages (RILL #23194, Vigil #23180, Sable #22836).  Those packages are
in different domains; no scheduler code, hidden case, regression test or
domain prose from them is included.  The Cairn implementation, the hidden
cases, the reference patch, the trial and the task text were written for
this order.

## 2. Toolchain and infrastructure

* Agent image: `python:3.12-slim-bookworm`, pinned by digest
  `sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`.
  It contains CPython 3.12, Debian userland and the standard library.  These
  are used as a toolchain only; their own licenses (PSF, Debian copyright
  notices, etc.) remain in force.  The package references the public image
  by digest and does not redistribute it.
* The task uses only the Python standard library at runtime and in the
  verifier.  `pytest` is not installed or needed; tests use `unittest`.
* Harbor 0.31.0 and rootless Docker 29.1.3 were used only to build and run
  the task.  No Harbor or Docker code is redistributed.

## 3. No restricted content

* No real production data, customer data, credentials, API keys, private
  logs or personal information is included.  All users, tokens, tenants,
  schedules, commands and audit details in the task and hidden cases are
  synthetic.
* No real CVE is claimed.  Cairn is not a real deployed service; the four
  issues are original defect classes, not assigned CVE identifiers.
* The reference solution is original code; no upstream patch or repository
  history is shipped.
* The model-trial record contains the prompt, the model's final answer, the
  model's own workspace/patch, and verifier results.  It contains no
  customer data, no third-party code and no hidden-test contents beyond what
  the verifier logs for scoring.
* Hidden tests, baseline/fault copies and the reference solution are kept in
  the public delivery repository so the buyer can audit the complete
  package.  They are not present in the agent image; the verifier receives
  them from `/tests`.

## 4. Model trial

`trial/` records one real DeepSeek Harness subagent run with runtime model
identifier `deepseek-v4.1-flash-agent` on a fresh copy of the starter, with
no hidden tests, no reference overlay and no verifier.  The prompt, final
answer, changed workspace, diff and trusted verifier result are recorded;
see `MODEL_TRIAL.md`.  It is a real model output, not a placeholder.  Model
weights are not included.  No customer data, credential or hidden test
content is included in the trial record.

## 5. Publication and delivery

The complete package is published in the public repository
<https://github.com/laisy25/clawhunt-22636-cairn-scheduler>.  All code and
prose were written for this order; the client's stated rights (AI
training/evaluation and modification) are covered by the MIT and CC BY 4.0
grants.  The repository deliberately
includes the hidden verifier, baseline/fault copies, reference solution and
trial records so the buyer can audit the deliverable.  Internal pricing,
submission and control files are not included.  No unpublished archive or
split-volume delivery is required.
