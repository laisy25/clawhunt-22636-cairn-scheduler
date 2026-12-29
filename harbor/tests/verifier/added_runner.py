"""Run unittest files and record a per-test outcome map.

The candidate package is supplied through PYTHONPATH by the parent verifier.
"""

import argparse
import json
import sys
import unittest

parser = argparse.ArgumentParser()
parser.add_argument("--tests", required=True)
parser.add_argument("--out", required=True)
args = parser.parse_args()


class RecordingResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.outcomes = {}

    def addSuccess(self, test):
        self.outcomes[str(test)] = "ok"
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.outcomes[str(test)] = "fail"
        super().addFailure(test, err)

    def addError(self, test, err):
        self.outcomes[str(test)] = "error"
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.outcomes[str(test)] = "skip"
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self.outcomes[str(test)] = "ok"
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.outcomes[str(test)] = "fail"
        super().addUnexpectedSuccess(test)


def main():
    payload = {"tests": {}, "error": ""}
    try:
        loader = unittest.TestLoader()
        suite = loader.discover(args.tests, pattern="test_*.py", top_level_dir=args.tests)
        result = RecordingResult()
        suite.run(result)
        payload["tests"] = result.outcomes
        payload["run"] = result.testsRun
        payload["failures"] = len(result.failures)
        payload["errors"] = len(result.errors)
    except Exception as exc:  # noqa: BLE001
        payload["error"] = "%s: %s" % (type(exc).__name__, exc)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    print("tests: %d" % len(payload["tests"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
