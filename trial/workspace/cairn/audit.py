"""Audit recording and text rendering."""

from __future__ import annotations

import json


class Audit:
    def __init__(self, store):
        self.store = store

    def record(self, tenant, actor, action, target, details, now):
        payload = json.dumps(
            details, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        )
        self.store.insert_audit(
            int(now), tenant, actor, action, str(target), payload
        )

    def events(self, tenant):
        rows = self.store.audit_events(tenant)
        output = []
        for row in rows:
            item = dict(row)
            item["tenant"] = item.pop("tenant_id")
            item["details"] = json.loads(item["details"])
            output.append(item)
        return output

    def render(self, events):
        lines = []
        for event in events:
            tenant = event["tenant"] if "tenant" in event else event["tenant_id"]
            details = event["details"]
            if isinstance(details, str):
                details = json.loads(details)
            lines.append(
                "#{} {} tenant={} actor={} target={} details={}".format(
                    int(event["seq"]),
                    event["action"],
                    _canonical(tenant),
                    _canonical(event["actor"]),
                    _canonical(event["target"]),
                    _canonical(details),
                )
            )
        return "".join(line + "\n" for line in lines)


def _canonical(value):
    """Compact, ASCII-only JSON used for every audit field."""
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    )
