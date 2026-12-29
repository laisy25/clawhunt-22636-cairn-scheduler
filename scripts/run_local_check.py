"""Local end-to-end check for the Cairn task package.

Runs the verifier against the baseline and against a temporary reference
tree, checks the expected totals, and validates the manifest and key docs.
No Docker or network is needed.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARBOR = ROOT / "harbor"
WORKSPACE = HARBOR / "environment" / "workspace"
SOLUTION = HARBOR / "solution"
VERIFIER = HARBOR / "tests" / "verifier" / "run_verifier.py"


def run_verifier(submission, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--submission",
            str(submission),
            "--out",
            str(out_dir / "rubric.json"),
            "--reward-dir",
            str(out_dir),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads((out_dir / "rubric.json").read_text(encoding="utf-8"))


def make_reference(destination):
    shutil.copytree(WORKSPACE, destination)
    for path in (SOLUTION / "cairn").glob("*.py"):
        shutil.copyfile(path, destination / "cairn" / path.name)
    shutil.copyfile(
        SOLUTION / "tests" / "test_security_regression.py",
        destination / "tests" / "test_security_regression.py",
    )
    shutil.copyfile(
        SOLUTION / "SECURITY_REPORT.md", destination / "SECURITY_REPORT.md"
    )


def main():
    problems = []
    manifest = json.loads(
        (HARBOR / "tests" / "verifier" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    import hashlib

    for rel, expected in manifest["baseline_files"].items():
        path = WORKSPACE / rel
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected:
            problems.append("manifest mismatch: " + rel)

    for required in (
        ROOT / "RUBRIC.md",
        ROOT / "BLOCKING_CRITERIA.md",
        ROOT / "SOURCES_AND_LICENSES.md",
        ROOT / "MODEL_TRIAL.md",
        WORKSPACE / "docs" / "SPEC.md",
        WORKSPACE / "docs" / "SECURITY_ADVISORY.md",
        WORKSPACE / "tests" / "test_public.py",
    ):
        if not required.is_file():
            problems.append("missing: " + str(required.relative_to(ROOT)))

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        reference = tmp / "reference"
        make_reference(reference)
        ref = run_verifier(reference, tmp / "ref")
        base = run_verifier(WORKSPACE, tmp / "base")
        print("reference: total %.2f reward %d" % (ref["total"], ref["reward"]))
        print("baseline:  total %.2f reward %d" % (base["total"], base["reward"]))
        if ref["total"] != 100.0 or ref["reward"] != 1:
            problems.append("reference is not 100/reward 1")
        if base["reward"] != 0 or base["total"] != 53.0:
            problems.append("baseline is not 53/reward 0")

    if problems:
        print("FAIL")
        for problem in problems:
            print(" -", problem)
        return 1
    print("PASS: manifest, documents, reference and baseline checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
