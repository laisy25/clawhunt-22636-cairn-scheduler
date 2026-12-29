"""Reference regression tests for the four Cairn findings.

These tests must pass on the patched tree and fail on the vulnerable
baseline (at least one per finding family).
"""

import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timezone

from cairn import CairnError, CairnService

NODES = [
    {"name": "a", "command": "echo a"},
    {"name": "b", "command": "echo b", "depends_on": ["a"]},
]

AUDIT_LINE = re.compile(
    r'^#(\d+) ([a-z][a-z0-9._-]*) tenant=("(?:[^"\\]|\\.)*")'
    r' actor=("(?:[^"\\]|\\.)*") target=("(?:[^"\\]|\\.)*") details=(\{.*\})$'
)


def ts(year, month, day, hour=0, minute=0):
    return int(datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp())


class CairnSecurityRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.svc = CairnService(os.path.join(self.tmp.name, "cairn.db"))
        self.svc.bootstrap_tenant("alpha", max_leased_tasks=4)
        self.svc.bootstrap_tenant("beta", max_leased_tasks=4)
        self.svc.bootstrap_user("root", "tok-root")
        self.svc.bootstrap_user("alice", "tok-alice")
        self.svc.bootstrap_user("bob", "tok-bob")
        self.svc.bootstrap_user("carol", "tok-carol")
        self.svc.bootstrap_member("alpha", "root", "admin")
        self.svc.bootstrap_member("beta", "root", "admin")
        self.svc.bootstrap_member("alpha", "alice", "admin")
        self.svc.bootstrap_member("beta", "alice", "operator")
        self.svc.bootstrap_member("alpha", "bob", "operator")
        self.svc.bootstrap_member("alpha", "carol", "viewer")
        self.root_a = self.svc.authenticate("tok-root", "alpha")
        self.root_b = self.svc.authenticate("tok-root", "beta")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _schedule(self, tenant="alpha", name="sched", nodes=None, **kwargs):
        ctx = self.svc.authenticate("tok-root", tenant)
        return self.svc.create_schedule(
            ctx,
            name,
            kwargs.pop("cron", "0 12 * * *"),
            NODES if nodes is None else nodes,
            now=1000,
            **kwargs,
        )

    def _forbidden(self, function, *args, **kwargs):
        with self.assertRaises(CairnError) as raised:
            function(*args, **kwargs)
        self.assertEqual(raised.exception.code, "forbidden")

    def test_permission_cache_is_per_tenant(self):
        self.svc.bootstrap_member("beta", "bob", "viewer")
        self.svc.bootstrap_member("alpha", "bob", "operator")
        alpha_schedule = self._schedule("alpha")
        beta_schedule = self._schedule("beta")
        bob_a = self.svc.authenticate("tok-bob", "alpha")
        bob_b = self.svc.authenticate("tok-bob", "beta")
        self.svc.trigger(bob_a, alpha_schedule["schedule_id"], now=2000)
        self._forbidden(self.svc.trigger, bob_b, beta_schedule["schedule_id"], now=2001)
        # A cached denial must not deny a different role in another tenant.
        self.svc.bootstrap_member("alpha", "carol", "viewer")
        self.svc.bootstrap_member("beta", "carol", "operator")
        alpha_schedule2 = self._schedule("alpha", name="a2")
        beta_schedule2 = self._schedule("beta", name="b2")
        carol_a = self.svc.authenticate("tok-carol", "alpha")
        carol_b = self.svc.authenticate("tok-carol", "beta")
        self._forbidden(self.svc.trigger, carol_a, alpha_schedule2["schedule_id"], now=2002)
        self.svc.trigger(carol_b, beta_schedule2["schedule_id"], now=2003)

    def test_removed_member_cannot_trigger(self):
        schedule = self._schedule()
        bob = self.svc.authenticate("tok-bob", "alpha")
        self.svc.trigger(bob, schedule["schedule_id"], now=2000)
        self.svc.remove_member(self.root_a, "bob")
        self._forbidden(self.svc.trigger, bob, schedule["schedule_id"], now=2001)

    def test_cross_tenant_schedule_operations_not_found(self):
        schedule = self._schedule("beta")
        with self.assertRaises(CairnError) as raised:
            self.svc.get_schedule(self.root_a, schedule["schedule_id"])
        self.assertEqual(raised.exception.code, "not_found")
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(self.root_a, schedule["schedule_id"], now=2000)
        self.assertEqual(raised.exception.code, "not_found")
        with self.assertRaises(CairnError) as raised:
            self.svc.backfill(
                self.root_a,
                schedule["schedule_id"],
                ts(2026, 1, 1),
                ts(2026, 1, 2),
                now=2001,
            )
        self.assertEqual(raised.exception.code, "not_found")
        self.assertEqual(self.svc.list_runs(self.root_b), [])

    def test_cross_tenant_run_task_and_lease_not_found(self):
        schedule = self._schedule("beta")
        run = self.svc.trigger(self.root_b, schedule["schedule_id"], now=2000)
        task = self.svc.claim(self.root_b, "w-beta", now=2000, lease_seconds=10)
        for function, args in (
            (self.svc.get_run, (run["run_id"],)),
            (self.svc.list_tasks, (run["run_id"],)),
            (self.svc.get_task, (task["task_id"],)),
        ):
            with self.assertRaises(CairnError) as raised:
                function(self.root_a, *args)
            self.assertEqual(raised.exception.code, "not_found")
        for function, kwargs in (
            (self.svc.heartbeat, {"now": 2001}),
            (self.svc.complete, {"now": 2001, "success": True}),
        ):
            with self.assertRaises(CairnError) as raised:
                function(self.root_a, task["task_id"], task["epoch"], **kwargs)
            self.assertEqual(raised.exception.code, "not_found")
        current = self.svc.get_task(self.root_b, task["task_id"])
        self.assertEqual(current["status"], "leased")
        self.assertEqual(current["lease_until"], 2010)

    def test_cross_tenant_claim_and_quota_are_isolated(self):
        self.svc.bootstrap_tenant("gamma", max_leased_tasks=1)
        self.svc.bootstrap_tenant("delta", max_leased_tasks=1)
        self.svc.bootstrap_member("gamma", "root", "admin")
        self.svc.bootstrap_member("delta", "root", "admin")
        gamma = self.svc.authenticate("tok-root", "gamma")
        delta = self.svc.authenticate("tok-root", "delta")
        gamma_schedule = self.svc.create_schedule(
            gamma, "gamma", "0 12 * * *", NODES, now=1000
        )
        delta_schedule = self.svc.create_schedule(
            delta, "delta", "0 12 * * *", NODES, now=1000
        )
        self.svc.trigger(gamma, gamma_schedule["schedule_id"], now=2000)
        gamma_task = self.svc.claim(gamma, "w-gamma", now=2000)
        self.assertIsNotNone(gamma_task)
        self.svc.trigger(delta, delta_schedule["schedule_id"], now=2001)
        delta_task = self.svc.claim(delta, "w-delta", now=2001)
        self.assertIsNotNone(delta_task)
        self.assertNotEqual(delta_task["task_id"], gamma_task["task_id"])

    def test_stale_lease_after_reclaim_rejected(self):
        schedule = self._schedule()
        self.svc.trigger(self.root_a, schedule["schedule_id"], now=2000)
        first = self.svc.claim(self.root_a, "w1", now=2000, lease_seconds=10)
        second = self.svc.claim(self.root_a, "w2", now=2010, lease_seconds=10)
        self.assertEqual(second["epoch"], first["epoch"] + 1)
        for function, kwargs in (
            (self.svc.heartbeat, {"now": 2011}),
            (self.svc.complete, {"now": 2012, "success": True}),
        ):
            with self.assertRaises(CairnError) as raised:
                function(self.root_a, first["task_id"], first["epoch"], **kwargs)
            self.assertEqual(raised.exception.code, "lease_expired")
        current = self.svc.get_task(self.root_a, first["task_id"])
        self.assertEqual(current["status"], "leased")
        self.assertEqual(current["lease_owner"], "w2")
        self.assertEqual(current["epoch"], second["epoch"])

    def test_lease_expiry_boundary(self):
        schedule = self._schedule()
        self.svc.trigger(self.root_a, schedule["schedule_id"], now=2000)
        task = self.svc.claim(self.root_a, "w1", now=2000, lease_seconds=10)
        with self.assertRaises(CairnError) as raised:
            self.svc.heartbeat(self.root_a, task["task_id"], task["epoch"], now=2010)
        self.assertEqual(raised.exception.code, "lease_expired")
        with self.assertRaises(CairnError) as raised:
            self.svc.complete(
                self.root_a, task["task_id"], task["epoch"], now=2010, success=True
            )
        self.assertEqual(raised.exception.code, "lease_expired")
        self.assertEqual(
            self.svc.get_task(self.root_a, task["task_id"])["status"], "leased"
        )

    def test_audit_text_is_canonical_json(self):
        schedule = self._schedule()
        self.svc.trigger(self.root_a, schedule["schedule_id"], now=2000)
        text = self.svc.audit_text(self.root_a)
        self.assertTrue(text.endswith("\n"))
        lines = text.splitlines()
        self.assertEqual(len(lines), 2)
        parsed = []
        for line in lines:
            match = AUDIT_LINE.match(line)
            self.assertIsNotNone(match, line)
            details = json.loads(match.group(6))
            self.assertEqual(
                json.dumps(
                    details, ensure_ascii=True, sort_keys=True, separators=(",", ":")
                ),
                match.group(6),
            )
            parsed.append(
                {
                    "action": match.group(2),
                    "target": json.loads(match.group(5)),
                    "details": details,
                }
            )
        self.assertEqual(
            [item["action"] for item in parsed],
            ["schedule.created", "schedule.triggered"],
        )
        self.assertTrue(all(item["target"] == "sched" for item in parsed))

    def test_audit_newline_injection_one_line(self):
        name = "nightly\n#999 schedule.created tenant=alpha actor=forged target=x details={}"
        schedule = self._schedule(name=name)
        self.svc.trigger(self.root_a, schedule["schedule_id"], now=2000)
        text = self.svc.audit_text(self.root_a)
        self.assertTrue(text.isascii())
        lines = text.splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            match = AUDIT_LINE.match(line)
            self.assertIsNotNone(match, line)
            self.assertEqual(json.loads(match.group(5)), name)


if __name__ == "__main__":
    unittest.main()
