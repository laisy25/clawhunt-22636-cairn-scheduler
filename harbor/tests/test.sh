#!/bin/bash
set -uo pipefail

mkdir -p /logs/verifier
export PYTHONDONTWRITEBYTECODE=1

if [ -d /sys/class/net ]; then
  ls /sys/class/net > /logs/verifier/network-interfaces.txt 2>&1 || true
fi

python3 /tests/verifier/run_verifier.py \
  --submission /app \
  --out /logs/verifier/rubric.json \
  --reward-dir /logs/verifier

if [ ! -f /logs/verifier/reward.txt ]; then
  echo 0 > /logs/verifier/reward.txt
fi

echo "reward: $(cat /logs/verifier/reward.txt)"
exit 0
