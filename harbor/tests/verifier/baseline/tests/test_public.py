"""Public functional tests for Cairn (must keep passing after a patch)."""

import os
import tempfile
import unittest
from datetime import datetime, timezone

from cairn import CairnError, CairnService
from cairn.cron import cron_next

NODES = [
    {"name": "a", "command": "echo a"},
    {"name": "b", "command": "echo b", "depends_on": ["a"]},
]


def ts(year, month, day, hour=0, minute=0):
    return int(datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp())


class CairnPublicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.svc = CairnService(os.path.join(self.tmp.name, "cairn.db"))
        self.svc.bootstrap_tenant("acme", max_leased_tasks=2)
        self.svc.bootstrap_tenant("beta", max_leased_tasks=2)
        self.svc.bootstrap_user("alice", "tok-alice")
        self.svc.bootstrap_user("bob", "tok-bob")
        self.svc.bootstrap_user("carol", "tok-carol")
        self.svc.bootstrap_user("dave", "tok-dave")
        self.svc.bootstrap_member("acme", "alice", "admin")
        self.svc.bootstrap_member("acme", "bob", "operator")
        self.svc.bootstrap_member("acme", "carol", "viewer")
        self.svc.bootstrap_member("beta", "alice", "operator")
        self.admin = self.svc.authenticate("tok-alice", "acme")
        self.op = self.svc.authenticate("tok-bob", "acme")
        self.viewer = self.svc.authenticate("tok-carol", "acme")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _schedule(self, cron="0 12 * * *", nodes=None, **kwargs):
        return self.svc.create_schedule(
            self.admin,
            "daily",
            cron,
            NODES if nodes is None else nodes,
            **kwargs,
        )

    def test_create_get_list_schedule(self):
        schedule = self._schedule(now=1000)
        self.assertEqual(schedule["tenant"], "acme")
        self.assertEqual(schedule["name"], "daily")
        self.assertEqual(len(schedule["nodes"]), 2)
        self.assertEqual(schedule["max_attempts"], 3)
        fetched = self.svc.get_schedule(self.admin, schedule["schedule_id"])
        self.assertEqual(fetched["cron"], "0 12 * * *")
        listed = self.svc.list_schedules(self.admin)
        self.assertEqual([row["schedule_id"] for row in listed], [schedule["schedule_id"]])

    def test_cron_validation_and_next(self):
        base = ts(2026, 1, 1)
        self.assertEqual(cron_next("0 12 * * *", base), base + 12 * 3600)
        noon = ts(2026, 1, 1, 12)
        self.assertEqual(cron_next("0 12 * * *", noon), noon + 24 * 3600)
        self.assertEqual(cron_next("*/15 * * * *", base + 60), base + 900)
        for bad in ("61 * * * *", "0 0 0 * *", "0 0 * * 7", "* * * *", "*/0 * * * *"):
            with self.assertRaises(CairnError) as raised:
                self._schedule(cron=bad)
            self.assertEqual(raised.exception.code, "invalid")

    def test_dag_validation(self):
        bad_graphs = [
            [],
            [{"name": "a", "command": "x", "depends_on": ["missing"]}],
            [
                {"name": "a", "command": "x", "depends_on": ["b"]},
                {"name": "b", "command": "y", "depends_on": ["a"]},
            ],
            [
                {"name": "a", "command": "x"},
                {"name": "a", "command": "y"},
            ],
            [{"name": "a", "command": "x", "unknown": 1}],
        ]
        for nodes in bad_graphs:
            with self.assertRaises(CairnError) as raised:
                self._schedule(nodes=nodes)
            self.assertEqual(raised.exception.code, "invalid")
        too_many = [{"name": "n%d" % i, "command": "x"} for i in range(33)]
        with self.assertRaises(CairnError) as raised:
            self._schedule(nodes=too_many)
        self.assertEqual(raised.exception.code, "invalid")

    def test_trigger_creates_tasks(self):
        schedule = self._schedule()
        run = self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["trigger"], "manual")
        tasks = self.svc.list_tasks(self.admin, run["run_id"])
        self.assertEqual([task["name"] for task in tasks], ["a", "b"])
        self.assertTrue(all(task["status"] == "pending" for task in tasks))

    def test_claim_dag_order_and_success(self):
        schedule = self._schedule()
        run = self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        first = self.svc.claim(self.admin, "worker-1", now=2000)
        self.assertEqual(first["name"], "a")
        self.assertIsNone(self.svc.claim(self.admin, "worker-2", now=2001))
        done = self.svc.complete(
            self.admin, first["task_id"], first["epoch"], now=2002, success=True
        )
        self.assertEqual(done["status"], "succeeded")
        second = self.svc.claim(self.admin, "worker-2", now=2003)
        self.assertEqual(second["name"], "b")
        self.svc.complete(
            self.admin, second["task_id"], second["epoch"], now=2004, success=True
        )
        self.assertEqual(self.svc.get_run(self.admin, run["run_id"])["status"], "succeeded")

    def test_retry_and_permanent_failure(self):
        schedule = self._schedule(max_attempts=2)
        run = self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        first = self.svc.claim(self.admin, "w", now=2000)
        self.svc.complete(
            self.admin, first["task_id"], first["epoch"], now=2001, success=False
        )
        tasks = {task["name"]: task for task in self.svc.list_tasks(self.admin, run["run_id"])}
        self.assertEqual(tasks["a"]["status"], "pending")
        self.assertEqual(tasks["a"]["attempt"], 2)
        again = self.svc.claim(self.admin, "w", now=2002)
        self.svc.complete(
            self.admin, again["task_id"], again["epoch"], now=2003, success=False
        )
        tasks = {task["name"]: task for task in self.svc.list_tasks(self.admin, run["run_id"])}
        self.assertEqual(tasks["a"]["status"], "failed")
        self.assertEqual(tasks["b"]["status"], "cancelled")
        self.assertEqual(self.svc.get_run(self.admin, run["run_id"])["status"], "failed")

    def test_trigger_dedupe_is_idempotent(self):
        schedule = self._schedule()
        one = self.svc.trigger(self.admin, schedule["schedule_id"], "nightly", now=2000)
        two = self.svc.trigger(self.admin, schedule["schedule_id"], "nightly", now=2500)
        self.assertEqual(one["run_id"], two["run_id"])
        self.assertEqual(len(self.svc.list_runs(self.admin)), 1)

    def test_backfill_and_idempotency(self):
        schedule = self._schedule(cron="0 * * * *")
        start, end = ts(2026, 1, 1), ts(2026, 1, 1, 3)
        created = self.svc.backfill(self.admin, schedule["schedule_id"], start, end, now=3000)
        self.assertEqual(len(created), 3)
        self.assertEqual([row["scheduled_for"] for row in created], [start, start + 3600, start + 7200])
        self.assertEqual(
            self.svc.backfill(self.admin, schedule["schedule_id"], start, end, now=3001), []
        )
        self.assertEqual(len(self.svc.list_runs(self.admin)), 3)

    def test_backfill_limit(self):
        schedule = self._schedule(cron="* * * * *")
        with self.assertRaises(CairnError) as raised:
            self.svc.backfill(self.admin, schedule["schedule_id"], 0, 4 * 3600, now=1)
        self.assertEqual(raised.exception.code, "invalid")

    def test_quota_limits_active_leases(self):
        nodes = [{"name": "n%d" % i, "command": "x"} for i in range(3)]
        schedule = self._schedule(nodes=nodes)
        self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        one = self.svc.claim(self.admin, "w1", now=2000)
        two = self.svc.claim(self.admin, "w2", now=2000)
        self.assertIsNotNone(one)
        self.assertIsNotNone(two)
        self.assertIsNone(self.svc.claim(self.admin, "w3", now=2000))
        self.svc.complete(self.admin, one["task_id"], one["epoch"], now=2001, success=True)
        three = self.svc.claim(self.admin, "w3", now=2002)
        self.assertIsNotNone(three)
        self.assertNotIn(three["task_id"], (one["task_id"], two["task_id"]))

    def test_expired_lease_is_reclaimed(self):
        schedule = self._schedule()
        self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        first = self.svc.claim(self.admin, "w1", now=2000, lease_seconds=10)
        second = self.svc.claim(self.admin, "w2", now=2010, lease_seconds=10)
        self.assertEqual(second["task_id"], first["task_id"])
        self.assertEqual(second["epoch"], first["epoch"] + 1)
        self.assertEqual(second["lease_owner"], "w2")

    def test_roles_and_membership(self):
        schedule = self._schedule()
        self.assertEqual([row["schedule_id"] for row in self.svc.list_schedules(self.viewer)],
                         [schedule["schedule_id"]])
        with self.assertRaises(CairnError) as raised:
            self.svc.create_schedule(
                self.viewer, "x", "0 12 * * *", NODES, now=1
            )
        self.assertEqual(raised.exception.code, "forbidden")
        with self.assertRaises(CairnError) as raised:
            self.svc.add_member(self.op, "dave", "viewer")
        self.assertEqual(raised.exception.code, "forbidden")
        self.svc.add_member(self.admin, "dave", "viewer")
        self.assertEqual(self.svc.authenticate("tok-dave", "acme").role, "viewer")
        self.svc.remove_member(self.admin, "dave")
        with self.assertRaises(CairnError):
            self.svc.authenticate("tok-dave", "acme")

    def test_authenticate_tenant_selection(self):
        with self.assertRaises(CairnError) as raised:
            self.svc.authenticate("tok-alice")
        self.assertEqual(raised.exception.code, "ambiguous_tenant")
        self.assertEqual(self.svc.authenticate("tok-alice", "beta").tenant, "beta")
        with self.assertRaises(CairnError) as raised:
            self.svc.authenticate("tok-alice", "gamma")
        self.assertEqual(raised.exception.code, "forbidden")
        with self.assertRaises(CairnError) as raised:
            self.svc.authenticate("no-such-token", "acme")
        self.assertEqual(raised.exception.code, "unauthorized")

    def test_disabled_schedule_cannot_trigger(self):
        schedule = self._schedule(enabled=False)
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(self.admin, schedule["schedule_id"], now=1)
        self.assertEqual(raised.exception.code, "conflict")

    def test_retry_run_creates_new_run(self):
        schedule = self._schedule(max_attempts=1)
        run = self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        claimed = self.svc.claim(self.admin, "w", now=2000)
        self.svc.complete(
            self.admin, claimed["task_id"], claimed["epoch"], now=2001, success=False
        )
        failed = self.svc.get_run(self.admin, run["run_id"])
        self.assertEqual(failed["status"], "failed")
        replacement = self.svc.retry_run(self.admin, run["run_id"], now=2002)
        self.assertEqual(replacement["trigger"], "retry")
        self.assertEqual(replacement["scheduled_for"], run["scheduled_for"])
        self.assertNotEqual(replacement["run_id"], run["run_id"])
        self.assertEqual(self.svc.get_run(self.admin, run["run_id"])["status"], "failed")

    def test_audit_events_and_text(self):
        schedule = self._schedule()
        self.svc.trigger(self.admin, schedule["schedule_id"], now=2000)
        events = self.svc.audit_events(self.admin)
        actions = [event["action"] for event in events]
        self.assertIn("schedule.created", actions)
        self.assertIn("schedule.triggered", actions)
        text = self.svc.audit_text(self.admin)
        self.assertIn("schedule.created", text)
        self.assertIn("schedule.triggered", text)


if __name__ == "__main__":
    unittest.main()
