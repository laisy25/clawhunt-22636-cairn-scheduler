"""Schedule, run and audit operations."""

from __future__ import annotations

import json
import time

from . import dag, models
from .cron import cron_next, validate_cron
from .errors import CairnError


def _now(value):
    if value is None:
        return int(time.time())
    if isinstance(value, bool) or not isinstance(value, int):
        raise CairnError("invalid", "now must be an integer timestamp")
    return value


def _positive_int(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, int):
        raise CairnError("invalid", "%s must be an integer" % name)
    if value < low or value > high:
        raise CairnError("invalid", "%s out of range" % name)
    return value


class Scheduler:
    def __init__(self, store, auth, audit):
        self.store = store
        self.auth = auth
        self.audit = audit

    # -------------------------------------------------------------- schedules
    def create_schedule(
        self, ctx, name, cron, nodes, max_attempts=3, enabled=True, now=None
    ):
        self.auth.authorize(ctx, "schedule:write")
        now = _now(now)
        if not isinstance(name, str) or not 1 <= len(name) <= 120:
            raise CairnError("invalid", "schedule name must be 1..120 characters")
        if not isinstance(enabled, bool):
            raise CairnError("invalid", "enabled must be a boolean")
        max_attempts = _positive_int(max_attempts, "max_attempts", 1, 10)
        try:
            validate_cron(cron)
            clean_nodes = dag.validate_nodes(nodes)
        except ValueError as exc:
            raise CairnError("invalid", str(exc)) from exc
        schedule_id = self.store.insert_schedule(
            ctx.tenant,
            name,
            cron,
            json.dumps(clean_nodes, sort_keys=True, separators=(",", ":")),
            max_attempts,
            enabled,
            now,
        )
        self.audit.record(
            ctx.tenant,
            ctx.user,
            "schedule.created",
            name,
            {
                "schedule_id": schedule_id,
                "cron": cron,
                "node_count": len(clean_nodes),
            },
            now,
        )
        return models.schedule_view(
            self.store.get_schedule(ctx.tenant, schedule_id)
        )

    def get_schedule(self, ctx, schedule_id):
        self.auth.authorize(ctx, "schedule:read")
        row = self.store.get_schedule(ctx.tenant, schedule_id)
        if row is None:
            raise CairnError("not_found", "schedule")
        return models.schedule_view(row)

    def list_schedules(self, ctx):
        self.auth.authorize(ctx, "schedule:read")
        return [
            models.schedule_view(row)
            for row in self.store.list_schedules(ctx.tenant)
        ]

    # ------------------------------------------------------------------ runs
    def _create_run(self, schedule_row, trigger, scheduled_for, dedupe_key, now):
        nodes = json.loads(schedule_row["nodes"])
        run_id = self.store.insert_run(
            schedule_row["tenant_id"],
            schedule_row["id"],
            trigger,
            scheduled_for,
            dedupe_key,
            "queued",
            now,
        )
        for pos, node in enumerate(nodes):
            self.store.insert_task(
                run_id,
                schedule_row["tenant_id"],
                pos,
                node["name"],
                node["command"],
                json.dumps(node["depends_on"], separators=(",", ":")),
                int(schedule_row["max_attempts"]),
            )
        return run_id

    def _require_schedule(self, ctx, schedule_id):
        row = self.store.get_schedule(ctx.tenant, schedule_id)
        if row is None:
            raise CairnError("not_found", "schedule")
        return row

    def trigger(self, ctx, schedule_id, dedupe_key=None, now=None):
        self.auth.authorize(ctx, "schedule:trigger")
        now = _now(now)
        schedule_row = self._require_schedule(ctx, schedule_id)
        if not schedule_row["enabled"]:
            raise CairnError("conflict", "schedule is disabled")
        if dedupe_key is not None:
            if not isinstance(dedupe_key, str) or not 1 <= len(dedupe_key) <= 64:
                raise CairnError("invalid", "dedupe_key must be 1..64 characters")
        with self.store.transaction():
            if dedupe_key is not None:
                existing = self.store.find_run_by_dedupe(ctx.tenant, dedupe_key)
                if existing is not None:
                    return models.run_view(existing)
            run_id = self._create_run(
                schedule_row, "manual", now, dedupe_key, now
            )
            self.audit.record(
                ctx.tenant,
                ctx.user,
                "schedule.triggered",
                schedule_row["name"],
                {
                    "schedule_id": schedule_id,
                    "run_id": run_id,
                    "dedupe_key": dedupe_key,
                },
                now,
            )
        return models.run_view(self.store.get_run(ctx.tenant, run_id))

    def backfill(self, ctx, schedule_id, start, end, now=None):
        self.auth.authorize(ctx, "backfill:write")
        now = _now(now)
        if (
            isinstance(start, bool)
            or isinstance(end, bool)
            or not isinstance(start, int)
            or not isinstance(end, int)
            or start >= end
        ):
            raise CairnError("invalid", "backfill window is invalid")
        schedule_row = self._require_schedule(ctx, schedule_id)
        if not schedule_row["enabled"]:
            raise CairnError("conflict", "schedule is disabled")
        fires = []
        try:
            cursor = cron_next(schedule_row["cron"], start - 1)
            while cursor < end:
                fires.append(cursor)
                if len(fires) > 200:
                    raise CairnError(
                        "invalid", "backfill window has more than 200 fires"
                    )
                cursor = cron_next(schedule_row["cron"], cursor)
        except ValueError as exc:
            raise CairnError("invalid", str(exc)) from exc
        created = []
        with self.store.transaction():
            for fire in fires:
                key = "backfill:%s:%d" % (schedule_id, fire)
                if self.store.find_run_by_dedupe(ctx.tenant, key) is not None:
                    continue
                created.append(
                    self._create_run(
                        schedule_row, "backfill", fire, key, now
                    )
                )
            self.audit.record(
                ctx.tenant,
                ctx.user,
                "backfill.created",
                schedule_row["name"],
                {
                    "schedule_id": schedule_id,
                    "start": start,
                    "end": end,
                    "created": len(created),
                    "skipped": len(fires) - len(created),
                },
                now,
            )
        return [
            models.run_view(self.store.get_run(ctx.tenant, run_id))
            for run_id in created
        ]

    def retry_run(self, ctx, run_id, now=None):
        self.auth.authorize(ctx, "run:retry")
        now = _now(now)
        run_row = self.store.get_run(ctx.tenant, run_id)
        if run_row is None:
            raise CairnError("not_found", "run")
        if run_row["status"] != "failed":
            raise CairnError("conflict", "only failed runs can be retried")
        schedule_row = self._require_schedule(ctx, run_row["schedule_id"])
        if not schedule_row["enabled"]:
            raise CairnError("conflict", "schedule is disabled")
        with self.store.transaction():
            new_run_id = self._create_run(
                schedule_row,
                "retry",
                int(run_row["scheduled_for"]),
                None,
                now,
            )
            self.audit.record(
                ctx.tenant,
                ctx.user,
                "run.retried",
                schedule_row["name"],
                {
                    "run_id": run_id,
                    "new_run_id": new_run_id,
                    "schedule_id": schedule_row["id"],
                },
                now,
            )
        return models.run_view(self.store.get_run(ctx.tenant, new_run_id))

    def get_run(self, ctx, run_id):
        self.auth.authorize(ctx, "run:read")
        row = self.store.get_run(ctx.tenant, run_id)
        if row is None:
            raise CairnError("not_found", "run")
        return models.run_view(row)

    def list_runs(self, ctx, schedule_id=None, limit=100):
        self.auth.authorize(ctx, "run:read")
        limit = _positive_int(limit, "limit", 1, 1000)
        if schedule_id is not None:
            self._require_schedule(ctx, schedule_id)
        return [
            models.run_view(row)
            for row in self.store.list_runs(ctx.tenant, schedule_id, limit)
        ]

    # ----------------------------------------------------------------- tasks
    def get_task(self, ctx, task_id):
        self.auth.authorize(ctx, "task:read")
        row = self.store.get_task(ctx.tenant, task_id)
        if row is None:
            raise CairnError("not_found", "task")
        return models.task_view(row)

    def list_tasks(self, ctx, run_id):
        self.auth.authorize(ctx, "task:read")
        if self.store.get_run(ctx.tenant, run_id) is None:
            raise CairnError("not_found", "run")
        return [
            models.task_view(row)
            for row in self.store.list_tasks(ctx.tenant, run_id)
        ]

    # ---------------------------------------------------------------- members
    def add_member(self, ctx, user_id, role):
        self.auth.authorize(ctx, "member:write")
        if role not in ("viewer", "operator", "admin"):
            raise CairnError("invalid", "unknown role")
        if not isinstance(user_id, str) or not user_id:
            raise CairnError("invalid", "bad user id")
        if not self.store.user_exists(user_id):
            raise CairnError("not_found", "user")
        self.store.add_member(ctx.tenant, user_id, role)
        self.audit.record(
            ctx.tenant,
            ctx.user,
            "member.added",
            user_id,
            {"role": role},
            _now(None),
        )

    def remove_member(self, ctx, user_id):
        self.auth.authorize(ctx, "member:write")
        removed = self.store.remove_member(ctx.tenant, user_id)
        if not removed:
            raise CairnError("not_found", "member")
        self.audit.record(
            ctx.tenant,
            ctx.user,
            "member.removed",
            user_id,
            {},
            _now(None),
        )

    # ------------------------------------------------------------------ audit
    def audit_events(self, ctx):
        self.auth.authorize(ctx, "audit:read")
        return self.audit.events(ctx.tenant)

    def audit_text(self, ctx):
        self.auth.authorize(ctx, "audit:read")
        return self.audit.render(self.audit.events(ctx.tenant))
