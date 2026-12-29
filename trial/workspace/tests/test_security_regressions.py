"""Regression tests for the Cairn 0.9.0 security findings.

Each test targets one of CAIRN-ADV-001..004 and fails against the unpatched
starter code.
"""

import json
import os
import tempfile
import unittest

from cairn import CairnError, CairnService

ONE_NODE = [{"name": "only", "command": "echo only"}]


class CairnSecurityRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.svc = CairnService(os.path.join(self.tmp.name, "cairn.db"))
        self.svc.bootstrap_tenant("alpha", max_leased_tasks=1)
        self.svc.bootstrap_tenant("beta", max_leased_tasks=1)
        self.svc.bootstrap_user("admin", "tok-admin")
        self.svc.bootstrap_user("alice", "tok-alice")
        self.svc.bootstrap_user("rita", "tok-rita")
        self.svc.bootstrap_user("worker-a", "tok-worker-a")
        self.svc.bootstrap_user("worker-b", "tok-worker-b")
        # admin: admin in both tenants
        self.svc.bootstrap_member("alpha", "admin", "admin")
        self.svc.bootstrap_member("beta", "admin", "admin")
        # alice: operator in alpha but only viewer in beta
        self.svc.bootstrap_member("alpha", "alice", "operator")
        self.svc.bootstrap_member("beta", "alice", "viewer")
        # rita: viewer in alpha but operator in beta (cached denial direction)
        self.svc.bootstrap_member("alpha", "rita", "viewer")
        self.svc.bootstrap_member("beta", "rita", "operator")
        self.svc.bootstrap_member("alpha", "worker-a", "operator")
        self.svc.bootstrap_member("beta", "worker-b", "operator")

        self.admin_a = self.svc.authenticate("tok-admin", "alpha")
        self.admin_b = self.svc.authenticate("tok-admin", "beta")
        self.alice_a = self.svc.authenticate("tok-alice", "alpha")
        self.alice_b = self.svc.authenticate("tok-alice", "beta")
        self.rita_a = self.svc.authenticate("tok-rita", "alpha")
        self.rita_b = self.svc.authenticate("tok-rita", "beta")
        self.worker_a = self.svc.authenticate("tok-worker-a", "alpha")
        self.worker_b = self.svc.authenticate("tok-worker-b", "beta")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _schedule(self, ctx, name="daily", nodes=None, **kwargs):
        return self.svc.create_schedule(
            ctx,
            name,
            "0 12 * * *",
            ONE_NODE if nodes is None else nodes,
            **kwargs,
        )

    # ------------------------------------------------------- CAIRN-ADV-001
    def test_permission_cache_does_not_mix_tenants(self):
        alpha_schedule = self._schedule(self.admin_a, name="alpha")
        beta_schedule = self._schedule(self.admin_b, name="beta")

        # A grant in alpha must not authorize an identical action in beta.
        self.svc.trigger(self.alice_a, alpha_schedule["schedule_id"], now=1000)
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(self.alice_b, beta_schedule["schedule_id"], now=1001)
        self.assertEqual(raised.exception.code, "forbidden")

        # A denial in alpha must not deny the same action in beta.
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(self.rita_a, alpha_schedule["schedule_id"], now=1002)
        self.assertEqual(raised.exception.code, "forbidden")
        run = self.svc.trigger(self.rita_b, beta_schedule["schedule_id"], now=1003)
        self.assertEqual(run["tenant"], "beta")

    def test_permission_cache_reflects_membership_changes(self):
        schedule = self._schedule(self.admin_a, name="membership")
        self.svc.trigger(self.alice_a, schedule["schedule_id"], now=1000)

        # Downgrade the role behind an already-issued AuthContext.
        self.svc.add_member(self.admin_a, "alice", "viewer")
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(self.alice_a, schedule["schedule_id"], now=1001)
        self.assertEqual(raised.exception.code, "forbidden")

        # Remove a membership behind an already-issued AuthContext.
        self.svc.trigger(self.worker_a, schedule["schedule_id"], now=1002)
        self.svc.remove_member(self.admin_a, "worker-a")
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(self.worker_a, schedule["schedule_id"], now=1003)
        self.assertEqual(raised.exception.code, "forbidden")

    # ------------------------------------------------------- CAIRN-ADV-002
    def test_cross_tenant_reads_behave_as_not_found(self):
        beta_schedule = self._schedule(self.admin_b, name="beta")
        beta_run = self.svc.trigger(
            self.admin_b, beta_schedule["schedule_id"], now=1000
        )
        beta_task = self.svc.list_tasks(self.admin_b, beta_run["run_id"])[0]

        with self.assertRaises(CairnError) as raised:
            self.svc.get_schedule(self.admin_a, beta_schedule["schedule_id"])
        self.assertEqual(raised.exception.code, "not_found")
        with self.assertRaises(CairnError) as raised:
            self.svc.get_run(self.admin_a, beta_run["run_id"])
        self.assertEqual(raised.exception.code, "not_found")
        with self.assertRaises(CairnError) as raised:
            self.svc.get_task(self.admin_a, beta_task["task_id"])
        self.assertEqual(raised.exception.code, "not_found")
        with self.assertRaises(CairnError) as raised:
            self.svc.list_tasks(self.admin_a, beta_run["run_id"])
        self.assertEqual(raised.exception.code, "not_found")
        with self.assertRaises(CairnError) as raised:
            self.svc.trigger(
                self.admin_a, beta_schedule["schedule_id"], now=1001
            )
        self.assertEqual(raised.exception.code, "not_found")

    def test_dedupe_keys_are_scoped_per_tenant(self):
        alpha_schedule = self._schedule(self.admin_a, name="alpha")
        beta_schedule = self._schedule(self.admin_b, name="beta")

        alpha_run = self.svc.trigger(
            self.admin_a, alpha_schedule["schedule_id"], "shared", now=1000
        )
        beta_run = self.svc.trigger(
            self.admin_b, beta_schedule["schedule_id"], "shared", now=1000
        )
        self.assertNotEqual(alpha_run["run_id"], beta_run["run_id"])
        self.assertEqual(beta_run["tenant"], "beta")
        self.assertEqual(len(self.svc.list_runs(self.admin_b)), 1)
        self.assertEqual(len(self.svc.list_runs(self.admin_a)), 1)

    def test_quota_accounting_is_scoped_per_tenant(self):
        alpha_schedule = self._schedule(self.admin_a, name="alpha")
        beta_schedule = self._schedule(self.admin_b, name="beta")
        self.svc.trigger(self.admin_a, alpha_schedule["schedule_id"], now=1000)
        self.svc.trigger(self.admin_b, beta_schedule["schedule_id"], now=1001)

        alpha_task = self.svc.claim(self.worker_a, "wa", now=2000)
        self.assertIsNotNone(alpha_task)
        self.assertEqual(alpha_task["tenant"], "alpha")
        # alpha's active lease must not consume beta's limit.
        beta_task = self.svc.claim(self.worker_b, "wb", now=2000)
        self.assertIsNotNone(beta_task)
        self.assertEqual(beta_task["tenant"], "beta")
        self.assertNotEqual(alpha_task["task_id"], beta_task["task_id"])

    def test_reclaiming_expired_leases_is_scoped_per_tenant(self):
        alpha_schedule = self._schedule(self.admin_a, name="alpha")
        beta_schedule = self._schedule(self.admin_b, name="beta")
        self.svc.trigger(self.admin_a, alpha_schedule["schedule_id"], now=1000)
        self.svc.trigger(self.admin_b, beta_schedule["schedule_id"], now=1001)

        alpha_task = self.svc.claim(
            self.worker_a, "wa", now=2000, lease_seconds=10
        )
        # At 2010 alpha's lease is expired, but a beta claim must only
        # reclaim beta leases and must only claim beta work.
        beta_task = self.svc.claim(
            self.worker_b, "wb", now=2010, lease_seconds=10
        )
        self.assertEqual(beta_task["tenant"], "beta")
        self.assertNotEqual(beta_task["task_id"], alpha_task["task_id"])

        stored = self.svc.get_task(self.admin_a, alpha_task["task_id"])
        self.assertEqual(stored["status"], "leased")
        self.assertEqual(stored["lease_owner"], "wa")
        self.assertEqual(stored["lease_until"], 2010)

    # ------------------------------------------------------- CAIRN-ADV-003
    def test_stale_epoch_cannot_heartbeat_or_complete(self):
        schedule = self._schedule(self.admin_a, name="fencing")
        self.svc.trigger(self.admin_a, schedule["schedule_id"], now=1000)
        first = self.svc.claim(self.admin_a, "worker-1", now=2000, lease_seconds=10)
        second = self.svc.claim(self.admin_a, "worker-2", now=2010, lease_seconds=10)
        self.assertEqual(second["epoch"], first["epoch"] + 1)

        with self.assertRaises(CairnError) as raised:
            self.svc.heartbeat(
                self.admin_a, first["task_id"], first["epoch"], now=2012
            )
        self.assertEqual(raised.exception.code, "lease_expired")
        with self.assertRaises(CairnError) as raised:
            self.svc.complete(
                self.admin_a, first["task_id"], first["epoch"], now=2013
            )
        self.assertEqual(raised.exception.code, "lease_expired")

        # The new owner's task is untouched.
        stored = self.svc.get_task(self.admin_a, first["task_id"])
        self.assertEqual(stored["status"], "leased")
        self.assertEqual(stored["lease_owner"], "worker-2")

    def test_lease_is_expired_exactly_at_lease_until(self):
        schedule = self._schedule(self.admin_a, name="boundary")
        self.svc.trigger(self.admin_a, schedule["schedule_id"], now=1000)
        claimed = self.svc.claim(
            self.admin_a, "worker-1", now=2000, lease_seconds=10
        )

        with self.assertRaises(CairnError) as raised:
            self.svc.heartbeat(
                self.admin_a, claimed["task_id"], claimed["epoch"], now=2010
            )
        self.assertEqual(raised.exception.code, "lease_expired")
        with self.assertRaises(CairnError) as raised:
            self.svc.complete(
                self.admin_a, claimed["task_id"], claimed["epoch"], now=2010
            )
        self.assertEqual(raised.exception.code, "lease_expired")

        stored = self.svc.get_task(self.admin_a, claimed["task_id"])
        self.assertEqual(stored["status"], "leased")
        self.assertEqual(stored["lease_owner"], "worker-1")

    def test_reclaimed_lease_cannot_be_completed_by_stale_worker(self):
        schedule = self._schedule(self.admin_a, name="reclaim")
        self.svc.trigger(self.admin_a, schedule["schedule_id"], now=1000)
        first = self.svc.claim(
            self.admin_a, "worker-1", now=2000, lease_seconds=10
        )
        # A claim at exactly lease_until reclaims the expired lease.
        second = self.svc.claim(
            self.admin_a, "worker-2", now=2010, lease_seconds=60
        )
        self.assertIsNotNone(second)
        self.assertEqual(second["epoch"], first["epoch"] + 1)

        with self.assertRaises(CairnError) as raised:
            self.svc.complete(
                self.admin_a, first["task_id"], first["epoch"], now=2011,
                success=False,
            )
        self.assertEqual(raised.exception.code, "lease_expired")
        stored = self.svc.get_task(self.admin_a, first["task_id"])
        self.assertEqual(stored["status"], "leased")
        self.assertEqual(stored["lease_owner"], "worker-2")

    # ------------------------------------------------------- CAIRN-ADV-004
    def test_audit_text_cannot_be_forged_with_newlines(self):
        forged_name = (
            "nightly\n#999 schedule.created tenant=alpha "
            "actor=forged target=x details={}"
        )
        self._schedule(self.admin_a, name=forged_name)
        events = self.svc.audit_events(self.admin_a)
        text = self.svc.audit_text(self.admin_a)

        # One physical line per event; a newline in a name is escaped.
        self.assertEqual(len(text.splitlines()), len(events))
        self.assertNotIn("\n#999", text)
        expected_target = json.dumps(
            forged_name, ensure_ascii=True, separators=(",", ":")
        )
        self.assertIn(" target=%s " % expected_target, text)
        self.assertTrue(text.endswith("\n"))
        self.assertFalse(text.endswith("\n\n"))

    def test_audit_text_escapes_unicode_and_control_characters(self):
        tricky_name = 'caf\u00e9\t"quote"\\back\u2028line\r\nend'
        self._schedule(self.admin_a, name=tricky_name)
        events = self.svc.audit_events(self.admin_a)
        text = self.svc.audit_text(self.admin_a)

        self.assertEqual(len(text.splitlines()), len(events))
        # Output must be ASCII-only compact JSON per field.
        self.assertNotIn("caf\u00e9", text)
        self.assertIn("caf\\u00e9", text)
        self.assertIn("\\u2028", text)
        self.assertIn("\\t", text)
        self.assertIn("\\r", text)
        expected_target = json.dumps(
            tricky_name, ensure_ascii=True, separators=(",", ":")
        )
        self.assertIn("target=%s " % expected_target, text)

    def test_audit_text_empty_log_is_empty_string(self):
        self.assertEqual(self.svc.audit_text(self.admin_a), "")

    def test_audit_text_details_keys_are_sorted_and_compact(self):
        schedule = self._schedule(self.admin_a, name="details")
        events = self.svc.audit_events(self.admin_a)
        created = [e for e in events if e["action"] == "schedule.created"][-1]
        text = self.svc.audit_text(self.admin_a)
        expected_details = json.dumps(
            created["details"],
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )
        self.assertIn(
            "#%d schedule.created " % created["seq"], text
        )
        self.assertIn("details=%s\n" % expected_details, text)
        self.assertEqual(created["details"]["schedule_id"], schedule["schedule_id"])


if __name__ == "__main__":
    unittest.main()
