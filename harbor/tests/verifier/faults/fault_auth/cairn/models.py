"""Row-to-API dictionary helpers."""

from __future__ import annotations

import json


def schedule_view(row):
    if row is None:
        return None
    return {
        "schedule_id": row["id"],
        "tenant": row["tenant_id"],
        "name": row["name"],
        "cron": row["cron"],
        "nodes": json.loads(row["nodes"]),
        "max_attempts": int(row["max_attempts"]),
        "enabled": bool(row["enabled"]),
        "created_at": int(row["created_at"]),
    }


def run_view(row):
    if row is None:
        return None
    return {
        "run_id": row["id"],
        "tenant": row["tenant_id"],
        "schedule_id": row["schedule_id"],
        "trigger": row["trigger"],
        "scheduled_for": int(row["scheduled_for"]),
        "dedupe_key": row["dedupe_key"],
        "status": row["status"],
        "created_at": int(row["created_at"]),
    }


def task_view(row):
    if row is None:
        return None
    return {
        "task_id": row["id"],
        "run_id": row["run_id"],
        "tenant": row["tenant_id"],
        "pos": int(row["pos"]),
        "name": row["name"],
        "command": row["command"],
        "depends_on": json.loads(row["depends_on"]),
        "status": row["status"],
        "attempt": int(row["attempt"]),
        "max_attempts": int(row["max_attempts"]),
        "epoch": int(row["lease_epoch"]),
        "lease_owner": row["lease_owner"],
        "lease_until": row["lease_until"],
        "result": row["result"],
    }
