"""Run hidden black-box cases against a candidate package (subprocess)."""

import argparse
import json
import shutil
import sys
import tempfile
import traceback

parser = argparse.ArgumentParser()
parser.add_argument("--candidate", required=True)
parser.add_argument("--out", required=True)
args = parser.parse_args()

sys.path.append(args.candidate)
import hidden_cases  # noqa: E402

results = {}
for name, case in hidden_cases.CASES:
    tmp = tempfile.mkdtemp(prefix="cairn-case-")
    try:
        case(tmp)
        results[name] = {"ok": True, "error": ""}
    except Exception as exc:  # noqa: BLE001
        results[name] = {
            "ok": False,
            "error": "%s: %s" % (type(exc).__name__, exc),
            "trace": traceback.format_exc(limit=4),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

with open(args.out, "w", encoding="utf-8") as handle:
    json.dump({"cases": results}, handle, ensure_ascii=False, indent=2)
print("cases run: %d" % len(results))
