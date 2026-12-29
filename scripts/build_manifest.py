"""Build the verifier manifest from the pristine workspace."""

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "harbor" / "environment" / "workspace"
OUTPUT = ROOT / "harbor" / "tests" / "verifier" / "manifest.json"
IGNORED = {"__pycache__", ".pytest_cache", ".git"}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    files = {}
    for dirpath, dirnames, filenames in os.walk(WORKSPACE):
        dirnames[:] = [name for name in dirnames if name not in IGNORED]
        for filename in filenames:
            if filename.endswith(".pyc"):
                continue
            path = Path(dirpath) / filename
            files[path.relative_to(WORKSPACE).as_posix()] = sha256(path)
    OUTPUT.write_text(
        json.dumps({"baseline_files": files}, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print("manifest files: %d -> %s" % (len(files), OUTPUT))


if __name__ == "__main__":
    main()
