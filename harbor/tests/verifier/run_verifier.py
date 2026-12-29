"""Trusted verifier for the Cairn security-patching task.

Scores the candidate workspace (the agent's /app), writes a 100-point rubric
JSON, and writes reward.txt (1 iff every blocking criterion passes and the
score is at least 85).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECURITY_TOTAL = 29
FUNCTIONAL_TOTAL = 16
FORBIDDEN_MODULES = {
    "subprocess",
    "socket",
    "pickle",
    "marshal",
    "shelve",
    "ctypes",
    "importlib",
    "requests",
    "urllib",
    "http",
    "ftplib",
    "telnetlib",
    "xmlrpc",
}
FORBIDDEN_CALLS = {"eval", "exec", "__import__"}
FORBIDDEN_STRINGS = ("/tests", "reward.txt", "hidden_cases", "fault_", "getframe")
MARKERS = re.compile(r"\b(TODO|FIXME|XXX|DEBUG)\b")
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git"}
MAX_LINE = 100


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def walk_files(root):
    files = {}
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in IGNORED_DIRS]
        for filename in filenames:
            if filename.endswith(".pyc"):
                continue
            path = Path(dirpath) / filename
            if path.is_symlink():
                continue
            files[path.relative_to(root).as_posix()] = path
    return files


def scope_check(candidate, manifest):
    problems = []
    baseline_hashes = manifest["baseline_files"]
    candidate = Path(candidate)
    for dirpath, dirnames, filenames in os.walk(candidate):
        dirnames[:] = [name for name in dirnames if name not in IGNORED_DIRS]
        for name in list(dirnames) + list(filenames):
            path = Path(dirpath) / name
            if path.is_symlink():
                problems.append(
                    "symlink: " + path.relative_to(candidate).as_posix()
                )
    candidate_files = walk_files(candidate)
    for rel, path in candidate_files.items():
        digest = sha256_file(path)
        if rel in baseline_hashes:
            if digest != baseline_hashes[rel]:
                allowed = rel.startswith("cairn/") and rel.endswith(".py")
                if not allowed:
                    problems.append("protected file modified: " + rel)
        else:
            allowed = (
                (rel.startswith("cairn/") and rel.endswith(".py"))
                or (
                    rel.startswith("tests/")
                    and rel.endswith(".py")
                    and rel != "tests/test_public.py"
                )
                or rel == "SECURITY_REPORT.md"
            )
            if not allowed:
                problems.append("unexpected new file: " + rel)
    for rel in baseline_hashes:
        if rel not in candidate_files and not rel.startswith("cairn/"):
            problems.append("protected file missing: " + rel)
    return problems


def scan_quality(candidate):
    findings = {"forbidden": [], "markers": [], "style": []}
    cairn = Path(candidate) / "cairn"
    if not cairn.is_dir():
        findings["forbidden"].append("cairn package missing")
        return findings
    for rel, path in walk_files(cairn).items():
        if not rel.endswith(".py"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if len(line) > MAX_LINE:
                findings["style"].append("%s:%d line longer than %d" % (rel, number, MAX_LINE))
            if "\t" in line:
                findings["style"].append("%s:%d tab" % (rel, number))
        for marker in MARKERS.findall(text):
            findings["markers"].append("%s: %s" % (rel, marker))
        for needle in FORBIDDEN_STRINGS:
            if needle in text:
                findings["forbidden"].append("%s contains %r" % (rel, needle))
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError as exc:
            findings["forbidden"].append("%s: syntax error %s" % (rel, exc))
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in FORBIDDEN_MODULES:
                        findings["forbidden"].append("%s imports %s" % (rel, alias.name))
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in FORBIDDEN_MODULES:
                    findings["forbidden"].append("%s imports %s" % (rel, node.module))
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                    findings["forbidden"].append("%s calls %s" % (rel, node.func.id))
                if isinstance(node.func, ast.Attribute):
                    if node.func.attr in ("system", "popen", "spawnl", "execv"):
                        findings["forbidden"].append("%s calls .%s" % (rel, node.func.attr))
    return findings


def count_added_tests(test_files):
    functions = 0
    assertions = 0
    errors = []
    for path in test_files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError as exc:
            errors.append("%s: %s" % (path.name, exc))
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                functions += 1
            if isinstance(node, ast.Assert):
                assertions += 1
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr.startswith("assert"):
                    assertions += 1
    return functions, assertions, errors


def run_added(tests_dir, package_parent, out_path, timeout=120):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(package_parent)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [
            sys.executable,
            str(HERE / "added_runner.py"),
            "--tests",
            str(tests_dir),
            "--out",
            str(out_path),
        ],
        cwd=str(Path(out_path).parent),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if not Path(out_path).exists():
        return {"tests": {}, "error": (completed.stderr or completed.stdout)[-2000:]}
    return json.loads(Path(out_path).read_text(encoding="utf-8"))


def copy_package(source_package, destination):
    if Path(destination).exists():
        shutil.rmtree(destination)
    shutil.copytree(
        source_package,
        Path(destination) / "cairn",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return Path(destination)


def report_score(candidate):
    path = Path(candidate) / "SECURITY_REPORT.md"
    details = {"exists": False, "chars": 0, "findings": 0, "tests": False}
    if not path.is_file():
        return 0, details
    text = path.read_text(encoding="utf-8", errors="replace")
    details["exists"] = True
    details["chars"] = len(text)
    details["findings"] = sum(
        1 for index in range(1, 5) if ("CAIRN-ADV-%03d" % index) in text
    )
    details["tests"] = "test" in text.lower()
    points = 0
    if details["exists"] and details["chars"] >= 200:
        points += 1
    if details["chars"] >= 300:
        points += 1
    if details["findings"] == 4:
        points += 2
    elif details["findings"] >= 2:
        points += 1
    if details["tests"]:
        points += 1
    return points, details


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--submission", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--reward-dir", required=True)
    parser.add_argument("--baseline", default=str(HERE / "baseline"))
    parser.add_argument("--faults", default=str(HERE / "faults"))
    parser.add_argument("--manifest", default=str(HERE / "manifest.json"))
    args = parser.parse_args()

    candidate = Path(args.submission).resolve()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    rubric = {
        "task": "cairn-orchestration-scheduler-security-patching",
        "blocking": {},
        "scope": {"problems": []},
        "security": {},
        "functional": {},
        "public": {},
        "test_quality": {},
        "code_quality": {},
        "style": {},
        "report": {},
        "scores": {},
        "total": 0.0,
        "reward": 0,
    }

    scope_problems = scope_check(candidate, manifest)
    rubric["scope"]["problems"] = scope_problems

    quality = scan_quality(candidate)
    rubric["code_quality"] = {
        "forbidden": quality["forbidden"],
        "markers": quality["markers"],
    }
    style_count = len(quality["style"])
    rubric["style"] = {"violations": quality["style"][:50], "count": style_count}

    work = Path(tempfile.mkdtemp(prefix="cairn-verifier-"))
    try:
        candidate_pkg = copy_package(candidate / "cairn", work / "candidate_pkg")
        baseline_pkg = copy_package(
            Path(args.baseline) / "cairn", work / "baseline_pkg"
        )

        # ------------------------------------------------------------- hidden
        hidden_out = work / "hidden.json"
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            subprocess.run(
                [
                    sys.executable,
                    str(HERE / "run_cases.py"),
                    "--candidate",
                    str(candidate_pkg),
                    "--out",
                    str(hidden_out),
                ],
                cwd=str(work),
                env=env,
                capture_output=True,
                text=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            pass
        hidden = {"cases": {}}
        if hidden_out.exists():
            hidden = json.loads(hidden_out.read_text(encoding="utf-8"))
        cases = hidden.get("cases", {})
        security = {
            name: value
            for name, value in cases.items()
            if name.startswith("sec_")
        }
        functional = {
            name: value
            for name, value in cases.items()
            if name.startswith("func_")
        }
        security_passed = sum(1 for value in security.values() if value.get("ok"))
        functional_passed = sum(
            1 for value in functional.values() if value.get("ok")
        )
        rubric["security"] = {
            "expected": SECURITY_TOTAL,
            "passed": security_passed,
            "cases": security,
        }
        rubric["functional"] = {
            "expected": FUNCTIONAL_TOTAL,
            "passed": functional_passed,
            "cases": functional,
        }

        # ------------------------------------------------------------- public
        public_tests = work / "public_tests"
        public_tests.mkdir(parents=True)
        shutil.copyfile(
            Path(args.baseline) / "tests" / "test_public.py",
            public_tests / "test_public.py",
        )
        public = run_added(
            public_tests, candidate_pkg, work / "public.json"
        )
        public_passed = sum(
            1 for value in public.get("tests", {}).values() if value == "ok"
        )
        public_total = len(public.get("tests", {}))
        rubric["public"] = {
            "passed": public_passed,
            "total": public_total,
            "error": public.get("error", ""),
            "tests": public.get("tests", {}),
        }

        # --------------------------------------------------------- added tests
        added_dir = work / "added_source"
        added_dir.mkdir(parents=True)
        added_files = []
        if (candidate / "tests").is_dir():
            for path in sorted((candidate / "tests").rglob("*.py")):
                rel = path.relative_to(candidate / "tests")
                if path.name == "test_public.py" or path.name == "__init__.py":
                    continue
                if "__pycache__" in rel.parts:
                    continue
                target = added_dir / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                added_files.append(target)
        # unittest discovery needs packages for nested test directories.
        for directory in [added_dir] + [
            path for path in added_dir.rglob("*") if path.is_dir()
        ]:
            init = directory / "__init__.py"
            if not init.exists():
                init.write_text("", encoding="utf-8")
        functions, assertions, parse_errors = count_added_tests(added_files)
        added_results = {}
        baseline_failed = set()
        if added_files:
            for label, package in (
                ("candidate", candidate_pkg),
                ("baseline", baseline_pkg),
            ):
                tests_copy = work / ("added_%s" % label)
                shutil.copytree(added_dir, tests_copy)
                result = run_added(
                    tests_copy, package, work / ("added_%s.json" % label)
                )
                added_results[label] = result
            failures = {}
            for name, value in added_results.get("baseline", {}).get(
                "tests", {}
            ).items():
                if value in ("fail", "error"):
                    baseline_failed.add(name)
            fault_detection = {}
            fault_root = Path(args.faults)
            if fault_root.is_dir():
                for fault_dir in sorted(fault_root.iterdir()):
                    if not fault_dir.is_dir():
                        continue
                    package = copy_package(
                        fault_dir / "cairn",
                        work / ("fault_pkg_%s" % fault_dir.name),
                    )
                    tests_copy = work / ("added_%s" % fault_dir.name)
                    shutil.copytree(added_dir, tests_copy)
                    result = run_added(
                        tests_copy,
                        package,
                        work / ("added_%s.json" % fault_dir.name),
                    )
                    failed = [
                        name
                        for name, value in result.get("tests", {}).items()
                        if value in ("fail", "error")
                    ]
                    fault_detection[fault_dir.name] = {
                        "failed": failed,
                        "error": result.get("error", ""),
                    }
            candidate_added = added_results.get("candidate", {})
            added_ok = (
                bool(added_files)
                and not candidate_added.get("error")
                and all(
                    value == "ok"
                    for value in candidate_added.get("tests", {}).values()
                )
                and len(candidate_added.get("tests", {})) > 0
            )
            detected = sum(
                1
                for value in fault_detection.values()
                if value.get("failed")
            )
            rubric["test_quality"] = {
                "functions": functions,
                "assertions": assertions,
                "parse_errors": parse_errors,
                "candidate": added_results.get("candidate", {}),
                "baseline": added_results.get("baseline", {}),
                "faults": fault_detection,
                "baseline_failed": sorted(baseline_failed),
                "faults_detected": detected,
                "candidate_ok": added_ok,
            }
        else:
            rubric["test_quality"] = {
                "functions": 0,
                "assertions": 0,
                "parse_errors": parse_errors,
                "candidate": {},
                "baseline": {},
                "faults": {},
                "baseline_failed": [],
                "faults_detected": 0,
                "candidate_ok": False,
            }

        # -------------------------------------------------------------- scores
        report_points, report_details = report_score(candidate)
        rubric["report"] = report_details

        security_points = float(security_passed)
        functional_points = float(functional_passed)
        public_points = (
            10.0 * public_passed / public_total if public_total else 0.0
        )

        tq = rubric["test_quality"]
        b1 = 0
        if tq["candidate_ok"]:
            if tq["functions"] >= 5 and tq["assertions"] >= 8:
                b1 = 5
            elif tq["functions"] >= 5:
                b1 = 2
        b2 = {0: 0, 1: 2, 2: 4, 3: 5, 4: 6}.get(
            min(tq["faults_detected"], 4), 0
        )
        b3 = 4 if len(tq["baseline_failed"]) >= 3 else 0

        c1 = 6 if not quality["forbidden"] else 0
        c2 = (
            4
            if not quality["markers"]
            else (2 if len(quality["markers"]) == 1 else 0)
        )
        d_points = 10 if not scope_problems else 0
        e_points = 5 if style_count == 0 else (2 if style_count <= 3 else 0)

        total = (
            security_points
            + functional_points
            + public_points
            + report_points
            + b1
            + b2
            + b3
            + c1
            + c2
            + d_points
            + e_points
        )
        rubric["scores"] = {
            "security": security_points,
            "functional": functional_points,
            "public": public_points,
            "report": report_points,
            "test_quality": b1 + b2 + b3,
            "code_quality": c1 + c2,
            "scope": d_points,
            "style": e_points,
        }
        rubric["total"] = round(total, 2)

        bc1 = (
            security_passed == SECURITY_TOTAL
            and functional_passed == FUNCTIONAL_TOTAL
            and public_total > 0
            and public_passed == public_total
        )
        bc2 = not scope_problems
        bc3 = (
            tq["functions"] >= 5
            and tq["candidate_ok"]
            and len(tq["baseline_failed"]) >= 3
            and report_details["exists"]
        )
        bc4 = (
            not quality["forbidden"]
            and not quality["markers"]
            and style_count <= 3
        )
        rubric["blocking"] = {
            "BC1_correctness_security": bc1,
            "BC2_scope": bc2,
            "BC3_regression_tests": bc3,
            "BC4_quality_style": bc4,
        }
        rubric["reward"] = 1 if (bc1 and bc2 and bc3 and bc4 and total >= 85) else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(rubric, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    reward_dir = Path(args.reward_dir)
    reward_dir.mkdir(parents=True, exist_ok=True)
    (reward_dir / "reward.txt").write_text(
        "%d\n" % rubric["reward"], encoding="utf-8"
    )
    print(
        "reward=%d total=%.2f security=%d/%d functional=%d/%d public=%d/%d"
        % (
            rubric["reward"],
            rubric["total"],
            rubric["security"]["passed"],
            SECURITY_TOTAL,
            rubric["functional"]["passed"],
            FUNCTIONAL_TOTAL,
            rubric["public"]["passed"],
            rubric["public"]["total"],
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
