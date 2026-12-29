"""Public service facade for Cairn."""

from __future__ import annotations

from .audit import Audit
from .auth import Authorizer
from .scheduler import Scheduler
from .store import Store
from .workers import Workers


class CairnService:
    """Multi-tenant orchestration scheduler.

    The ``bootstrap_*`` methods are setup-time administration calls.  All
    request-time operations take an ``AuthContext`` obtained from
    :meth:`authenticate` and enforce role permissions and tenant isolation.
    """

    def __init__(self, db_path=":memory:"):
        self.store = Store(db_path)
        self.auth = Authorizer(self.store)
        self.audit = Audit(self.store)
        self.scheduler = Scheduler(self.store, self.auth, self.audit)
        self.workers = Workers(self.store, self.auth, self.audit)

    def close(self):
        self.store.close()

    # ------------------------------------------------------------------ setup
    def bootstrap_tenant(self, tenant_id, max_leased_tasks=4):
        self.store.create_tenant(tenant_id, max_leased_tasks)

    def bootstrap_user(self, user_id, token, active=True):
        self.store.create_user(user_id, token, active)

    def bootstrap_member(self, tenant_id, user_id, role):
        if role not in ("viewer", "operator", "admin"):
            raise ValueError("unknown role")
        self.store.add_member(tenant_id, user_id, role)

    # ------------------------------------------------------------------- auth
    def authenticate(self, token, tenant=None):
        return self.auth.authenticate(token, tenant)

    def authorize(self, ctx, action):
        self.auth.authorize(ctx, action)

    # -------------------------------------------------------------- schedules
    def create_schedule(
        self, ctx, name, cron, nodes, max_attempts=3, enabled=True, now=None
    ):
        return self.scheduler.create_schedule(
            ctx, name, cron, nodes, max_attempts, enabled, now
        )

    def get_schedule(self, ctx, schedule_id):
        return self.scheduler.get_schedule(ctx, schedule_id)

    def list_schedules(self, ctx):
        return self.scheduler.list_schedules(ctx)

    # ------------------------------------------------------------------- runs
    def trigger(self, ctx, schedule_id, dedupe_key=None, now=None):
        return self.scheduler.trigger(ctx, schedule_id, dedupe_key, now)

    def backfill(self, ctx, schedule_id, start, end, now=None):
        return self.scheduler.backfill(ctx, schedule_id, start, end, now)

    def retry_run(self, ctx, run_id, now=None):
        return self.scheduler.retry_run(ctx, run_id, now)

    def get_run(self, ctx, run_id):
        return self.scheduler.get_run(ctx, run_id)

    def list_runs(self, ctx, schedule_id=None, limit=100):
        return self.scheduler.list_runs(ctx, schedule_id, limit)

    def get_task(self, ctx, task_id):
        return self.scheduler.get_task(ctx, task_id)

    def list_tasks(self, ctx, run_id):
        return self.scheduler.list_tasks(ctx, run_id)

    # ---------------------------------------------------------------- workers
    def claim(self, ctx, worker, now=None, lease_seconds=60):
        return self.workers.claim(ctx, worker, now, lease_seconds)

    def heartbeat(self, ctx, task_id, epoch, now=None, lease_seconds=60):
        return self.workers.heartbeat(ctx, task_id, epoch, now, lease_seconds)

    def complete(
        self, ctx, task_id, epoch, now=None, success=True, result=""
    ):
        return self.workers.complete(ctx, task_id, epoch, now, success, result)

    # ---------------------------------------------------------------- members
    def add_member(self, ctx, user_id, role):
        return self.scheduler.add_member(ctx, user_id, role)

    def remove_member(self, ctx, user_id):
        return self.scheduler.remove_member(ctx, user_id)

    # ------------------------------------------------------------------ audit
    def audit_events(self, ctx):
        return self.scheduler.audit_events(ctx)

    def audit_text(self, ctx):
        return self.scheduler.audit_text(ctx)
