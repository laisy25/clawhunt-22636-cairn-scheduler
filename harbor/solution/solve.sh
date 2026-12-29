#!/bin/bash
# Reference solution entrypoint (Harbor oracle agent).
set -euo pipefail

SOLUTION_DIR="${SOLUTION_DIR:-/solution}"
APP_DIR="${APP_DIR:-/app}"

cp "$SOLUTION_DIR/cairn/"*.py "$APP_DIR/cairn/"
cp "$SOLUTION_DIR/tests/test_security_regression.py" "$APP_DIR/tests/"
cp "$SOLUTION_DIR/SECURITY_REPORT.md" "$APP_DIR/SECURITY_REPORT.md"

python3 -m compileall -q "$APP_DIR/cairn"
echo "Cairn reference solution applied to $APP_DIR"
