"""SQLite persistence for Cairn.

The schema is created on first use.  Every public method takes the caller's
tenant where a tenant-scoped decision is needed.
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import contextmanager

from .errors import CairnError

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY,
    max_leased_tasks INTEGER NOT NULL DEFAULT 4
);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS members (
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (tenant_id, user_id)
);
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    cron TEXT NOT NULL,
    nodes TEXT NOT NULL,
    max_attempts INTEGER NOT NULL,
    enabled INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    schedule_id TEXT NOT NULL,
    trigger TEXT NOT NULL,
    scheduled_for INTEGER NOT NULL,
    dedupe_key TEXT,
    status TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_runs_dedupe
    ON runs(tenant_id, dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    pos INTEGER NOT NULL,
    name TEXT NOT NULL,
    command TEXT NOT NULL,
    depends_on TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    max_attempts INTEGER NOT NULL,
    lease_owner TEXT,
    lease_until INTEGER,
    lease_epoch INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tasks_run ON tasks(run_id, pos);
CREATE INDEX IF NOT EXISTS idx_tasks_tenant ON tasks(tenant_id, status);
CREATE TABLE IF NOT EXISTS audits (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    tenant_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audits_tenant ON audits(tenant_id, seq);
"""


def new_id(prefix):
    return prefix + uuid.uuid4().hex[:12]


class Store:
    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            path, timeout=30, isolation_level=None, check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)

    def close(self):
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    # ------------------------------------------------------------------ setup
    def create_tenant(self, tenant_id, max_leased_tasks=4):
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO tenants(id, max_leased_tasks) VALUES(?, ?)",
                    (tenant_id, int(max_leased_tasks)),
                )
            except sqlite3.IntegrityError as exc:
                raise CairnError("conflict", "tenant already exists") from exc

    def create_user(self, user_id, token, active=True):
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO users(id, token, active) VALUES(?, ?, ?)",
                    (user_id, token, 1 if active else 0),
                )
            except sqlite3.IntegrityError as exc:
                raise CairnError("conflict", "user or token already exists") from exc

    def add_member(self, tenant_id, user_id, role):
        with self._lock:
            self._conn.execute(
                "INSERT INTO members(tenant_id, user_id, role) VALUES(?, ?, ?) "
                "ON CONFLICT(tenant_id, user_id) DO UPDATE SET role=excluded.role",
                (tenant_id, user_id, role),
            )

    def remove_member(self, tenant_id, user_id):
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM members WHERE tenant_id=? AND user_id=?",
                (tenant_id, user_id),
            )
            return cursor.rowcount

    def get_principal(self, token):
        row = self._conn.execute(
            "SELECT * FROM users WHERE token=?", (token,)
        ).fetchone()
        return dict(row) if row else None

    def user_exists(self, user_id):
        row = self._conn.execute(
            "SELECT 1 FROM users WHERE id=?", (user_id,)
        ).fetchone()
        return row is not None

    def memberships(self, user_id):
        rows = self._conn.execute(
            "SELECT tenant_id, role FROM members WHERE user_id=? ORDER BY tenant_id",
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def role(self, tenant_id, user_id):
        row = self._conn.execute(
            "SELECT role FROM members WHERE tenant_id=? AND user_id=?",
            (tenant_id, user_id),
        ).fetchone()
        return row["role"] if row else None

    def tenant_limit(self, tenant_id):
        row = self._conn.execute(
            "SELECT max_leased_tasks FROM tenants WHERE id=?", (tenant_id,)
        ).fetchone()
        if row is None:
            return 0
        return int(row["max_leased_tasks"])

    # -------------------------------------------------------------- schedules
    def insert_schedule(
        self, tenant_id, name, cron, nodes_json, max_attempts, enabled, created_at
    ):
        schedule_id = new_id("sch_")
        with self._lock:
            self._conn.execute(
                "INSERT INTO schedules(id, tenant_id, name, cron, nodes, max_attempts,"
                " enabled, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    schedule_id,
                    tenant_id,
                    name,
                    cron,
                    nodes_json,
                    max_attempts,
                    1 if enabled else 0,
                    created_at,
                ),
            )
        return schedule_id

    def get_schedule(self, tenant_id, schedule_id):
        row = self._conn.execute(
            "SELECT * FROM schedules WHERE id=? AND tenant_id=?",
            (schedule_id, tenant_id),
        ).fetchone()
        return dict(row) if row else None

    def list_schedules(self, tenant_id):
        rows = self._conn.execute(
            "SELECT * FROM schedules WHERE tenant_id=? ORDER BY created_at, id",
            (tenant_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------- runs
    def insert_run(
        self, tenant_id, schedule_id, trigger, scheduled_for, dedupe_key, status, created_at
    ):
        run_id = new_id("run_")
        with self._lock:
            self._conn.execute(
                "INSERT INTO runs(id, tenant_id, schedule_id, trigger, scheduled_for,"
                " dedupe_key, status, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    tenant_id,
                    schedule_id,
                    trigger,
                    int(scheduled_for),
                    dedupe_key,
                    status,
                    int(created_at),
                ),
            )
        return run_id

    def insert_task(
        self, run_id, tenant_id, pos, name, command, depends_on_json, max_attempts
    ):
        task_id = new_id("task_")
        with self._lock:
            self._conn.execute(
                "INSERT INTO tasks(id, run_id, tenant_id, pos, name, command,"
                " depends_on, status, attempt, max_attempts, lease_epoch)"
                " VALUES(?, ?, ?, ?, ?, ?, ?, 'pending', 1, ?, 0)",
                (
                    task_id,
                    run_id,
                    tenant_id,
                    pos,
                    name,
                    command,
                    depends_on_json,
                    max_attempts,
                ),
            )
        return task_id

    def get_run(self, tenant_id, run_id):
        row = self._conn.execute(
            "SELECT * FROM runs WHERE id=? AND tenant_id=?",
            (run_id, tenant_id),
        ).fetchone()
        return dict(row) if row else None

    def list_runs(self, tenant_id, schedule_id=None, limit=100):
        if schedule_id is None:
            rows = self._conn.execute(
                "SELECT * FROM runs WHERE tenant_id=? ORDER BY created_at, id LIMIT ?",
                (tenant_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM runs WHERE tenant_id=? AND schedule_id=?"
                " ORDER BY created_at, id LIMIT ?",
                (tenant_id, schedule_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def find_run_by_dedupe(self, tenant_id, dedupe_key):
        row = self._conn.execute(
            "SELECT * FROM runs WHERE tenant_id=? AND dedupe_key=?"
            " ORDER BY created_at, id LIMIT 1",
            (tenant_id, dedupe_key),
        ).fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------ tasks
    def get_task(self, tenant_id, task_id):
        row = self._conn.execute(
            "SELECT * FROM tasks WHERE id=? AND tenant_id=?",
            (task_id, tenant_id),
        ).fetchone()
        return dict(row) if row else None

    def list_tasks(self, tenant_id, run_id):
        rows = self._conn.execute(
            "SELECT * FROM tasks WHERE run_id=? AND tenant_id=? ORDER BY pos",
            (run_id, tenant_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_ready_tasks(self, tenant_id, now):
        rows = self._conn.execute(
            "SELECT t.*, r.created_at AS run_created_at FROM tasks t"
            " JOIN runs r ON r.id=t.run_id AND r.tenant_id=t.tenant_id"
            " WHERE r.tenant_id=? AND t.tenant_id=?"
            " AND r.status IN ('queued', 'running')"
            " AND t.status='pending'"
            " ORDER BY r.created_at, r.id, t.pos",
            (tenant_id, tenant_id),
        ).fetchall()
        ready = []
        for row in rows:
            deps = self._depends(row)
            if not deps:
                ready.append(dict(row))
                continue
            placeholders = ",".join("?" for _ in deps)
            found = self._conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE run_id=? AND tenant_id=?"
                " AND status='succeeded' AND name IN (%s)" % placeholders,
                (row["run_id"], tenant_id, *deps),
            ).fetchone()[0]
            if found == len(deps):
                ready.append(dict(row))
        return ready

    def count_active_leases(self, tenant_id, now):
        row = self._conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE tenant_id=? AND status='leased'"
            " AND lease_until > ?",
            (tenant_id, int(now)),
        ).fetchone()
        return int(row[0])

    def reclaim_expired(self, tenant_id, now):
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE tasks SET status='pending', lease_owner=NULL,"
                " lease_until=NULL WHERE tenant_id=? AND status='leased'"
                " AND lease_until <= ?",
                (tenant_id, int(now)),
            )
            return cursor.rowcount

    def claim_task(self, tenant_id, task_id, worker, lease_until, epoch):
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status='leased', lease_owner=?, lease_until=?,"
                " lease_epoch=? WHERE id=? AND tenant_id=?",
                (worker, int(lease_until), int(epoch), task_id, tenant_id),
            )

    def set_run_running(self, tenant_id, run_id):
        with self._lock:
            self._conn.execute(
                "UPDATE runs SET status='running' WHERE id=? AND tenant_id=?"
                " AND status='queued'",
                (run_id, tenant_id),
            )

    def update_heartbeat(self, tenant_id, task_id, epoch, lease_until, now):
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE tasks SET lease_until=? WHERE id=? AND tenant_id=?"
                " AND status='leased' AND lease_epoch=? AND lease_until > ?",
                (int(lease_until), task_id, tenant_id, int(epoch), int(now)),
            )
            return cursor.rowcount

    # -------------------------------------------------------------- transitions
    def mark_succeeded(self, tenant_id, task_id, result):
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status='succeeded', result=?, lease_owner=NULL,"
                " lease_until=NULL WHERE id=? AND tenant_id=?",
                (result, task_id, tenant_id),
            )

    def mark_pending_retry(self, tenant_id, task_id, attempt, result):
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status='pending', attempt=?, result=?,"
                " lease_owner=NULL, lease_until=NULL WHERE id=? AND tenant_id=?",
                (int(attempt), result, task_id, tenant_id),
            )

    def mark_failed(self, tenant_id, task_id, result):
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status='failed', result=?, lease_owner=NULL,"
                " lease_until=NULL WHERE id=? AND tenant_id=?",
                (result, task_id, tenant_id),
            )

    def cancel_pending_tasks(self, tenant_id, run_id):
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status='cancelled' WHERE run_id=?"
                " AND tenant_id=? AND status='pending'",
                (run_id, tenant_id),
            )

    def set_run_status(self, tenant_id, run_id, status):
        with self._lock:
            self._conn.execute(
                "UPDATE runs SET status=? WHERE id=? AND tenant_id=?",
                (status, run_id, tenant_id),
            )

    def task_status_pairs(self, tenant_id, run_id):
        rows = self._conn.execute(
            "SELECT name, status FROM tasks WHERE run_id=? AND tenant_id=?",
            (run_id, tenant_id),
        ).fetchall()
        return [(row["name"], row["status"]) for row in rows]

    # ----------------------------------------------------------------- audits
    def insert_audit(self, ts, tenant_id, actor, action, target, details_json):
        with self._lock:
            self._conn.execute(
                "INSERT INTO audits(ts, tenant_id, actor, action, target, details)"
                " VALUES(?, ?, ?, ?, ?, ?)",
                (int(ts), tenant_id, actor, action, target, details_json),
            )

    def audit_events(self, tenant_id):
        rows = self._conn.execute(
            "SELECT * FROM audits WHERE tenant_id=? ORDER BY seq", (tenant_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _depends(row):
        import json

        return json.loads(row["depends_on"])
