"""Audit recording and text rendering."""

from __future__ import annotations

import json


def _json(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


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
            lines.append(
                "#{} {} tenant={} actor={} target={} details={}".format(
                    int(event["seq"]),
                    event["action"],
                    _json(event["tenant_id"]),
                    _json(event["actor"]),
                    _json(event["target"]),
                    event["details"],
                )
            )
        return "".join(line + "\n" for line in lines)
