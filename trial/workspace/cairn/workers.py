"""Task leasing: claim, heartbeat and completion."""

from __future__ import annotations

import time

from . import models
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


class Workers:
    def __init__(self, store, auth, audit):
        self.store = store
        self.auth = auth
        self.audit = audit

    def _require_task(self, ctx, task_id):
        row = self.store.get_task(ctx.tenant, task_id)
        if row is None:
            raise CairnError("not_found", "task")
        return row

    def claim(self, ctx, worker, now=None, lease_seconds=60):
        self.auth.authorize(ctx, "task:lease")
        now = _now(now)
        if not isinstance(worker, str) or not 1 <= len(worker) <= 64:
            raise CairnError("invalid", "worker must be 1..64 characters")
        lease_seconds = _positive_int(lease_seconds, "lease_seconds", 1, 3600)
        # Reclaiming, quota accounting, selection and the update form one
        # atomic transaction so concurrent claims cannot oversubscribe.
        with self.store.transaction():
            self.store.reclaim_expired(ctx.tenant, now)
            limit = self.store.tenant_limit(ctx.tenant)
            if self.store.count_active_leases(ctx.tenant, now) >= limit:
                return None
            ready = self.store.list_ready_tasks(ctx.tenant, now)
            if not ready:
                return None
            task = ready[0]
            epoch = int(task["lease_epoch"]) + 1
            lease_until = now + lease_seconds
            self.store.claim_task(
                ctx.tenant, task["id"], worker, lease_until, epoch
            )
            self.store.set_run_running(ctx.tenant, task["run_id"])
            self.audit.record(
                ctx.tenant,
                ctx.user,
                "task.claimed",
                task["name"],
                {
                    "task_id": task["id"],
                    "run_id": task["run_id"],
                    "worker": worker,
                    "epoch": epoch,
                    "lease_until": lease_until,
                },
                now,
            )
            return models.task_view(self.store.get_task(ctx.tenant, task["id"]))

    def heartbeat(self, ctx, task_id, epoch, now=None, lease_seconds=60):
        self.auth.authorize(ctx, "task:lease")
        now = _now(now)
        if isinstance(epoch, bool) or not isinstance(epoch, int):
            raise CairnError("invalid", "epoch must be an integer")
        lease_seconds = _positive_int(lease_seconds, "lease_seconds", 1, 3600)
        with self.store.transaction():
            task = self._require_task(ctx, task_id)
            if task["status"] != "leased":
                raise CairnError("conflict", "task is not leased")
            current_epoch = int(task["lease_epoch"])
            deadline = task["lease_until"]
            if (
                current_epoch != epoch
                or deadline is None
                or now >= int(deadline)
            ):
                raise CairnError("lease_expired", "lease epoch is stale or expired")
            lease_until = now + lease_seconds
            updated = self.store.update_heartbeat(
                ctx.tenant, task["id"], epoch, lease_until, now
            )
            if not updated:
                raise CairnError("lease_expired", "lease epoch is stale or expired")
            return {
                "task_id": task["id"],
                "epoch": current_epoch,
                "lease_until": lease_until,
            }

    def complete(
        self, ctx, task_id, epoch, now=None, success=True, result=""
    ):
        self.auth.authorize(ctx, "task:lease")
        now = _now(now)
        if isinstance(epoch, bool) or not isinstance(epoch, int):
            raise CairnError("invalid", "epoch must be an integer")
        if not isinstance(success, bool):
            raise CairnError("invalid", "success must be a boolean")
        if not isinstance(result, str) or len(result) > 2000:
            raise CairnError("invalid", "result must be at most 2000 characters")
        with self.store.transaction():
            task = self._require_task(ctx, task_id)
            if task["status"] != "leased":
                raise CairnError("conflict", "task is not leased")
            current_epoch = int(task["lease_epoch"])
            deadline = task["lease_until"]
            if (
                current_epoch != epoch
                or deadline is None
                or now >= int(deadline)
            ):
                raise CairnError("lease_expired", "lease epoch is stale or expired")
            run_id = task["run_id"]
            if success:
                self.store.mark_succeeded(ctx.tenant, task["id"], result)
                self.audit.record(
                    ctx.tenant,
                    ctx.user,
                    "task.completed",
                    task["name"],
                    {
                        "task_id": task["id"],
                        "run_id": run_id,
                        "worker": task["lease_owner"],
                        "epoch": current_epoch,
                    },
                    now,
                )
                self._recompute_run(ctx, run_id)
            else:
                attempt = int(task["attempt"])
                max_attempts = int(task["max_attempts"])
                if attempt < max_attempts:
                    self.store.mark_pending_retry(
                        ctx.tenant, task["id"], attempt + 1, result
                    )
                    self.audit.record(
                        ctx.tenant,
                        ctx.user,
                        "task.retry_scheduled",
                        task["name"],
                        {
                            "task_id": task["id"],
                            "run_id": run_id,
                            "attempt": attempt + 1,
                            "max_attempts": max_attempts,
                        },
                        now,
                    )
                    self._recompute_run(ctx, run_id)
                else:
                    self.store.mark_failed(ctx.tenant, task["id"], result)
                    self.store.cancel_pending_tasks(ctx.tenant, run_id)
                    self.audit.record(
                        ctx.tenant,
                        ctx.user,
                        "task.failed",
                        task["name"],
                        {
                            "task_id": task["id"],
                            "run_id": run_id,
                            "attempt": attempt,
                            "max_attempts": max_attempts,
                        },
                        now,
                    )
                    self._recompute_run(ctx, run_id)
            return models.task_view(self.store.get_task(ctx.tenant, task["id"]))

    def _recompute_run(self, ctx, run_id):
        run_row = self.store.get_run(ctx.tenant, run_id)
        if run_row is None:
            return None
        if run_row["status"] in ("failed", "cancelled"):
            return run_row["status"]
        statuses = [
            status
            for _, status in self.store.task_status_pairs(ctx.tenant, run_id)
        ]
        if statuses and all(status == "succeeded" for status in statuses):
            new_status = "succeeded"
        elif "failed" in statuses:
            new_status = "failed"
        elif any(status in ("leased", "succeeded") for status in statuses):
            new_status = "running"
        else:
            new_status = "queued"
        if new_status != run_row["status"]:
            self.store.set_run_status(ctx.tenant, run_id, new_status)
            if new_status == "failed":
                self.store.cancel_pending_tasks(ctx.tenant, run_id)
        return new_status
