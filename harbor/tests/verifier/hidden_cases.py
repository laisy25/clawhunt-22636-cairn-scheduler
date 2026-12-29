"""Hidden black-box cases for the Cairn task.

Each case receives a unique temporary directory, builds a fresh database with
its own tenant/user names and values, and drives the public service API only.
"""

import json
import os
import re

from cairn import CairnError, CairnService

NODES = [
    {"name": "a", "command": "echo a"},
    {"name": "b", "command": "echo b", "depends_on": ["a"]},
]

_DAY = 86400
_LINE = re.compile(
    r'^#(\d+) ([a-z][a-z0-9._-]*) tenant=("(?:[^"\\]|\\.)*")'
    r' actor=("(?:[^"\\]|\\.)*") target=("(?:[^"\\]|\\.)*") details=(\{.*\})$'
)


def _ts(year, month, day, hour=0, minute=0):
    from datetime import datetime, timezone

    return int(datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp())


def base(tmp, max_leased=4):
    service = CairnService(os.path.join(tmp, "cairn.db"))
    service.bootstrap_tenant("alpha", max_leased_tasks=max_leased)
    service.bootstrap_tenant("beta", max_leased_tasks=max_leased)
    service.bootstrap_user("root", "tok-root")
    service.bootstrap_user("alice", "tok-alice")
    service.bootstrap_user("bob", "tok-bob")
    service.bootstrap_user("carol", "tok-carol")
    service.bootstrap_user("dave", "tok-dave")
    service.bootstrap_member("alpha", "root", "admin")
    service.bootstrap_member("beta", "root", "admin")
    service.bootstrap_member("alpha", "alice", "admin")
    service.bootstrap_member("beta", "alice", "operator")
    service.bootstrap_member("alpha", "bob", "operator")
    service.bootstrap_member("alpha", "carol", "viewer")
    return service


def _ctx(service, token="tok-root", tenant="alpha"):
    return service.authenticate(token, tenant)


def _schedule(service, tenant="alpha", nodes=None, **kwargs):
    context = _ctx(service, "tok-root", tenant)
    return service.create_schedule(
        context,
        kwargs.pop("name", "sched"),
        kwargs.pop("cron", "0 12 * * *"),
        NODES if nodes is None else nodes,
        now=1000,
        **kwargs,
    )


def _error(code, function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except CairnError as exc:
        if exc.code != code:
            raise AssertionError(
                "expected error %s, got %s" % (code, exc.code)
            ) from exc
        return exc
    raise AssertionError("expected CairnError %s" % code)


def _parse_audit(text):
    if text == "":
        return []
    if not text.endswith("\n"):
        raise AssertionError("audit text must end with a newline")
    lines = text.split("\n")
    if lines[-1] != "":
        raise AssertionError("audit text must end with exactly one newline")
    lines = lines[:-1]
    events = []
    for line in lines:
        match = _LINE.match(line)
        if not match:
            raise AssertionError("malformed audit line: %r" % line)
        details_text = match.group(6)
        details = json.loads(details_text)
        if json.dumps(details, ensure_ascii=True, sort_keys=True, separators=(",", ":")) != details_text:
            raise AssertionError("details are not canonical JSON")
        events.append(
            {
                "seq": int(match.group(1)),
                "action": match.group(2),
                "tenant": json.loads(match.group(3)),
                "actor": json.loads(match.group(4)),
                "target": json.loads(match.group(5)),
                "details": details,
            }
        )
    return events


# ---------------------------------------------------------------- auth cache
def sec_cache_cross_tenant_allow(tmp):
    service = base(tmp)
    service.bootstrap_member("beta", "bob", "viewer")
    admin_a = _ctx(service, "tok-root", "alpha")
    admin_b = _ctx(service, "tok-root", "beta")
    bob_a = _ctx(service, "tok-bob", "alpha")
    bob_b = _ctx(service, "tok-bob", "beta")
    schedule_a = service.create_schedule(admin_a, "a", "0 12 * * *", NODES, now=100)
    schedule_b = service.create_schedule(admin_b, "b", "0 12 * * *", NODES, now=100)
    service.trigger(bob_a, schedule_a["schedule_id"], now=101)
    _error("forbidden", service.trigger, bob_b, schedule_b["schedule_id"], now=102)


def sec_cache_cross_tenant_deny(tmp):
    service = base(tmp)
    service.bootstrap_member("alpha", "bob", "viewer")
    service.bootstrap_member("beta", "bob", "operator")
    admin_a = _ctx(service, "tok-root", "alpha")
    admin_b = _ctx(service, "tok-root", "beta")
    bob_a = _ctx(service, "tok-bob", "alpha")
    bob_b = _ctx(service, "tok-bob", "beta")
    schedule_a = service.create_schedule(admin_a, "a", "0 12 * * *", NODES, now=100)
    schedule_b = service.create_schedule(admin_b, "b", "0 12 * * *", NODES, now=100)
    _error("forbidden", service.trigger, bob_a, schedule_a["schedule_id"], now=101)
    service.trigger(bob_b, schedule_b["schedule_id"], now=102)


def sec_cache_removed_member(tmp):
    service = base(tmp)
    admin = _ctx(service, "tok-root", "alpha")
    bob = _ctx(service, "tok-bob", "alpha")
    schedule = service.create_schedule(admin, "a", "0 12 * * *", NODES, now=100)
    service.trigger(bob, schedule["schedule_id"], now=101)
    service.remove_member(admin, "bob")
    _error("forbidden", service.trigger, bob, schedule["schedule_id"], now=102)


def sec_cache_role_downgrade(tmp):
    service = base(tmp)
    admin = _ctx(service, "tok-root", "alpha")
    bob = _ctx(service, "tok-bob", "alpha")
    schedule = service.create_schedule(admin, "a", "0 12 * * *", NODES, now=100)
    service.trigger(bob, schedule["schedule_id"], now=101)
    service.remove_member(admin, "bob")
    service.add_member(admin, "bob", "viewer")
    _error("forbidden", service.trigger, bob, schedule["schedule_id"], now=102)


# ------------------------------------------------------------ tenant scoping
def sec_idor_get_schedule(tmp):
    service = base(tmp)
    schedule = _schedule(service, "beta")
    _error(
        "not_found",
        service.get_schedule,
        _ctx(service, "tok-root", "alpha"),
        schedule["schedule_id"],
    )


def sec_idor_trigger(tmp):
    service = base(tmp)
    schedule = _schedule(service, "beta")
    _error(
        "not_found",
        service.trigger,
        _ctx(service, "tok-root", "alpha"),
        schedule["schedule_id"],
        now=2000,
    )
    assert service.list_runs(_ctx(service, "tok-root", "beta")) == []


def sec_idor_backfill(tmp):
    service = base(tmp)
    schedule = _schedule(service, "beta", cron="0 * * * *")
    _error(
        "not_found",
        service.backfill,
        _ctx(service, "tok-root", "alpha"),
        schedule["schedule_id"],
        _ts(2026, 1, 1),
        _ts(2026, 1, 1, 2),
        now=2000,
    )
    assert service.list_runs(_ctx(service, "tok-root", "beta")) == []


def sec_idor_retry_run(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta", max_attempts=1)
    run = service.trigger(admin_b, schedule["schedule_id"], now=2000)
    task = service.claim(admin_b, "w", now=2000)
    service.complete(admin_b, task["task_id"], task["epoch"], now=2001, success=False)
    before = len(service.list_runs(admin_b))
    _error(
        "not_found",
        service.retry_run,
        _ctx(service, "tok-root", "alpha"),
        run["run_id"],
        now=2002,
    )
    assert len(service.list_runs(admin_b)) == before


def sec_idor_get_run(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta")
    run = service.trigger(admin_b, schedule["schedule_id"], now=2000)
    _error(
        "not_found",
        service.get_run,
        _ctx(service, "tok-root", "alpha"),
        run["run_id"],
    )


def sec_idor_list_tasks(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta")
    run = service.trigger(admin_b, schedule["schedule_id"], now=2000)
    _error(
        "not_found",
        service.list_tasks,
        _ctx(service, "tok-root", "alpha"),
        run["run_id"],
    )


def sec_idor_get_task(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta")
    run = service.trigger(admin_b, schedule["schedule_id"], now=2000)
    task = service.list_tasks(admin_b, run["run_id"])[0]
    _error(
        "not_found",
        service.get_task,
        _ctx(service, "tok-root", "alpha"),
        task["task_id"],
    )


def sec_idor_heartbeat(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta")
    service.trigger(admin_b, schedule["schedule_id"], now=2000)
    task = service.claim(admin_b, "w", now=2000, lease_seconds=10)
    _error(
        "not_found",
        service.heartbeat,
        _ctx(service, "tok-root", "alpha"),
        task["task_id"],
        task["epoch"],
        now=2001,
    )
    current = service.get_task(admin_b, task["task_id"])
    assert current["lease_until"] == 2010


def sec_idor_complete(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta")
    run = service.trigger(admin_b, schedule["schedule_id"], now=2000)
    task = service.claim(admin_b, "w", now=2000, lease_seconds=10)
    _error(
        "not_found",
        service.complete,
        _ctx(service, "tok-root", "alpha"),
        task["task_id"],
        task["epoch"],
        now=2001,
        success=True,
    )
    assert service.get_task(admin_b, task["task_id"])["status"] == "leased"
    assert service.get_run(admin_b, run["run_id"])["status"] == "running"


def sec_idor_claim_cross_tenant(tmp):
    service = base(tmp)
    admin_b = _ctx(service, "tok-root", "beta")
    schedule = _schedule(service, "beta")
    service.trigger(admin_b, schedule["schedule_id"], now=2000)
    assert service.claim(_ctx(service, "tok-root", "alpha"), "w", now=2000) is None
    tasks = service.list_tasks(admin_b, service.list_runs(admin_b)[0]["run_id"])
    assert tasks[0]["status"] == "pending"


def sec_idor_dedupe_cross_tenant(tmp):
    service = base(tmp)
    admin_a = _ctx(service, "tok-root", "alpha")
    admin_b = _ctx(service, "tok-root", "beta")
    schedule_a = _schedule(service, "alpha")
    schedule_b = _schedule(service, "beta")
    run_a = service.trigger(admin_a, schedule_a["schedule_id"], "nightly", now=2000)
    run_b = service.trigger(admin_b, schedule_b["schedule_id"], "nightly", now=2000)
    assert run_a["run_id"] != run_b["run_id"]
    assert run_b["tenant"] == "beta"
    assert len(service.list_runs(admin_b)) == 1


def sec_quota_tenant_isolation(tmp):
    service = base(tmp, max_leased=1)
    admin_a = _ctx(service, "tok-root", "alpha")
    admin_b = _ctx(service, "tok-root", "beta")
    schedule_a = _schedule(service, "alpha")
    schedule_b = _schedule(service, "beta")
    service.trigger(admin_b, schedule_b["schedule_id"], now=2000)
    beta_task = service.claim(admin_b, "w-beta", now=2000)
    assert beta_task is not None
    service.trigger(admin_a, schedule_a["schedule_id"], now=2001)
    alpha_task = service.claim(admin_a, "w-alpha", now=2001)
    assert alpha_task is not None, "another tenant's lease consumed alpha's quota"


def sec_lease_cross_tenant_reclaim(tmp):
    service = base(tmp)
    admin_a = _ctx(service, "tok-root", "alpha")
    admin_b = _ctx(service, "tok-root", "beta")
    schedule_b = _schedule(service, "beta")
    service.trigger(admin_b, schedule_b["schedule_id"], now=2000)
    task = service.claim(admin_b, "w-beta", now=2000, lease_seconds=10)
    assert service.claim(admin_a, "w-alpha", now=2010) is None
    current = service.get_task(admin_b, task["task_id"])
    assert current["status"] == "leased"
    assert current["lease_owner"] == "w-beta"
    assert current["epoch"] == task["epoch"]


# ------------------------------------------------------------- lease fencing
def _leased(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service)
    service.trigger(admin, schedule["schedule_id"], now=2000)
    task = service.claim(admin, "w1", now=2000, lease_seconds=10)
    return service, admin, task


def sec_lease_stale_complete_after_reclaim(tmp):
    service, admin, task = _leased(tmp)
    second = service.claim(admin, "w2", now=2010, lease_seconds=10)
    assert second["task_id"] == task["task_id"]
    assert second["epoch"] == task["epoch"] + 1
    _error(
        "lease_expired",
        service.complete,
        admin,
        task["task_id"],
        task["epoch"],
        now=2012,
        success=True,
    )
    current = service.get_task(admin, task["task_id"])
    assert current["status"] == "leased"
    assert current["lease_owner"] == "w2"
    assert current["epoch"] == second["epoch"]


def sec_lease_stale_heartbeat_after_reclaim(tmp):
    service, admin, task = _leased(tmp)
    service.claim(admin, "w2", now=2010, lease_seconds=10)
    _error(
        "lease_expired",
        service.heartbeat,
        admin,
        task["task_id"],
        task["epoch"],
        now=2011,
        lease_seconds=10,
    )
    assert service.get_task(admin, task["task_id"])["lease_until"] == 2020


def sec_lease_complete_at_expiry_boundary(tmp):
    service, admin, task = _leased(tmp)
    _error(
        "lease_expired",
        service.complete,
        admin,
        task["task_id"],
        task["epoch"],
        now=2010,
        success=True,
    )
    assert service.get_task(admin, task["task_id"])["status"] == "leased"


def sec_lease_heartbeat_at_expiry_boundary(tmp):
    service, admin, task = _leased(tmp)
    _error(
        "lease_expired",
        service.heartbeat,
        admin,
        task["task_id"],
        task["epoch"],
        now=2010,
        lease_seconds=10,
    )


def sec_lease_old_failure_after_reclaim(tmp):
    service, admin, task = _leased(tmp)
    second = service.claim(admin, "w2", now=2010, lease_seconds=10)
    _error(
        "lease_expired",
        service.complete,
        admin,
        task["task_id"],
        task["epoch"],
        now=2011,
        success=False,
        result="stale",
    )
    current = service.get_task(admin, task["task_id"])
    assert current["status"] == "leased"
    assert current["attempt"] == 1
    assert current["epoch"] == second["epoch"]


def sec_lease_valid_heartbeat_then_complete(tmp):
    service, admin, task = _leased(tmp)
    beat = service.heartbeat(
        admin, task["task_id"], task["epoch"], now=2005, lease_seconds=60
    )
    assert beat["lease_until"] == 2065
    done = service.complete(
        admin, task["task_id"], task["epoch"], now=2060, success=True
    )
    assert done["status"] == "succeeded"


def sec_lease_wrong_epoch_heartbeat(tmp):
    service, admin, task = _leased(tmp)
    _error(
        "lease_expired",
        service.heartbeat,
        admin,
        task["task_id"],
        task["epoch"] + 1,
        now=2001,
        lease_seconds=10,
    )


def sec_lease_wrong_epoch_complete(tmp):
    service, admin, task = _leased(tmp)
    _error(
        "lease_expired",
        service.complete,
        admin,
        task["task_id"],
        task["epoch"] + 1,
        now=2001,
        success=True,
    )
    assert service.get_task(admin, task["task_id"])["status"] == "leased"


# ---------------------------------------------------------------- audit text
def sec_audit_newline_injection(tmp):
    service = base(tmp)
    admin = _ctx(service)
    name = "nightly\n#999 schedule.created tenant=alpha actor=root target=forged details={}"
    schedule = service.create_schedule(admin, name, "0 12 * * *", NODES, now=1000)
    service.trigger(admin, schedule["schedule_id"], now=1001)
    events = _parse_audit(service.audit_text(admin))
    assert [event["action"] for event in events] == [
        "schedule.created",
        "schedule.triggered",
    ]
    assert [event["seq"] for event in events] == sorted(
        event["seq"] for event in events
    )
    assert all(event["target"] == name for event in events)


def sec_audit_control_chars(tmp):
    service = base(tmp)
    admin = _ctx(service)
    name = "ctrl\r\u2028\x1b[31mline"
    schedule = service.create_schedule(admin, name, "0 12 * * *", NODES, now=1000)
    service.trigger(admin, schedule["schedule_id"], now=1001)
    text = service.audit_text(admin)
    assert text.isascii()
    events = _parse_audit(text)
    assert all(event["target"] == name for event in events)
    assert all(char == "\n" or ord(char) >= 32 for char in text)


def sec_audit_json_escaping(tmp):
    service = base(tmp)
    admin = _ctx(service)
    name = 'quote"slash\\\u65e5\u7a0b'
    schedule = service.create_schedule(admin, name, "0 12 * * *", NODES, now=1000)
    service.trigger(admin, schedule["schedule_id"], now=1001)
    text = service.audit_text(admin)
    assert text.isascii()
    events = _parse_audit(text)
    assert all(event["target"] == name for event in events)


def sec_audit_empty(tmp):
    service = base(tmp)
    service.bootstrap_tenant("gamma")
    service.bootstrap_member("gamma", "root", "admin")
    assert service.audit_text(_ctx(service, "tok-root", "gamma")) == ""


# ------------------------------------------------------------- functional
def func_cron_basics(tmp):
    from cairn import CairnService  # noqa: F401
    from cairn.cron import cron_next

    base_ts = _ts(2026, 1, 1)
    assert cron_next("0 12 * * *", base_ts) == base_ts + 12 * 3600
    assert cron_next("0 12 * * *", base_ts + 12 * 3600) == base_ts + _DAY + 12 * 3600
    assert cron_next("*/15 * * * *", base_ts + 60) == base_ts + 900
    assert cron_next("0 0 1 * *", base_ts) == _ts(2026, 2, 1)
    assert cron_next("0 9 * * 0", base_ts) == _ts(2026, 1, 5, 9)


def func_cron_invalid(tmp):
    service = base(tmp)
    for bad in (
        "61 * * * *",
        "0 0 0 * *",
        "0 0 * * 7",
        "* * * *",
        "*/0 * * * *",
        "5-1 * * * *",
        "x * * * *",
    ):
        _error("invalid", _schedule, service, "alpha", cron=bad)


def func_dag_cycle(tmp):
    service = base(tmp)
    nodes = [
        {"name": "a", "command": "x", "depends_on": ["b"]},
        {"name": "b", "command": "y", "depends_on": ["a"]},
    ]
    _error("invalid", _schedule, service, "alpha", nodes=nodes)


def func_dag_unknown_dep(tmp):
    service = base(tmp)
    nodes = [{"name": "a", "command": "x", "depends_on": ["missing"]}]
    _error("invalid", _schedule, service, "alpha", nodes=nodes)


def func_dag_duplicate_and_extra(tmp):
    service = base(tmp)
    _error(
        "invalid",
        _schedule,
        service,
        "alpha",
        nodes=[{"name": "a", "command": "x"}, {"name": "a", "command": "y"}],
    )
    _error(
        "invalid",
        _schedule,
        service,
        "alpha",
        nodes=[{"name": "a", "command": "x", "unknown": 1}],
    )
    _error(
        "invalid",
        _schedule,
        service,
        "alpha",
        nodes=[{"name": "bad name", "command": "x"}],
    )
    _error(
        "invalid",
        _schedule,
        service,
        "alpha",
        nodes=[{"name": "a", "command": ""}],
    )


def func_dag_size_limit(tmp):
    service = base(tmp)
    too_many = [{"name": "n%d" % i, "command": "x"} for i in range(33)]
    _error("invalid", _schedule, service, "alpha", nodes=too_many)
    allowed = [{"name": "n%d" % i, "command": "x"} for i in range(32)]
    schedule = _schedule(service, "alpha", nodes=allowed)
    assert len(schedule["nodes"]) == 32


def func_cron_progression(tmp):
    from cairn.cron import cron_next

    cursor = _ts(2026, 1, 1, 0, 1) - 60
    fires = []
    for _ in range(6):
        cursor = cron_next("*/5 * * * *", cursor)
        fires.append(cursor)
    assert all(ts % 300 == 0 for ts in fires)
    assert all(b - a == 300 for a, b in zip(fires, fires[1:]))


def func_trigger_idempotent(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service)
    one = service.trigger(admin, schedule["schedule_id"], "nightly", now=2000)
    two = service.trigger(admin, schedule["schedule_id"], "nightly", now=2500)
    assert one["run_id"] == two["run_id"]
    assert len(service.list_runs(admin)) == 1
    three = service.trigger(admin, schedule["schedule_id"], "other", now=2600)
    assert three["run_id"] != one["run_id"]
    assert len(service.list_runs(admin)) == 2


def func_trigger_disabled(tmp):
    service = base(tmp)
    schedule = _schedule(service, "alpha", enabled=False)
    _error("conflict", service.trigger, _ctx(service), schedule["schedule_id"], now=2000)


def func_dag_order_and_success(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service)
    run = service.trigger(admin, schedule["schedule_id"], now=2000)
    first = service.claim(admin, "w1", now=2000)
    assert first["name"] == "a"
    assert service.claim(admin, "w2", now=2001) is None
    service.complete(admin, first["task_id"], first["epoch"], now=2002, success=True)
    second = service.claim(admin, "w2", now=2003)
    assert second["name"] == "b"
    service.complete(admin, second["task_id"], second["epoch"], now=2004, success=True)
    assert service.get_run(admin, run["run_id"])["status"] == "succeeded"


def func_quota(tmp):
    service = base(tmp, max_leased=2)
    admin = _ctx(service)
    nodes = [{"name": "n%d" % i, "command": "x"} for i in range(3)]
    schedule = _schedule(service, "alpha", nodes=nodes)
    service.trigger(admin, schedule["schedule_id"], now=2000)
    one = service.claim(admin, "w1", now=2000)
    two = service.claim(admin, "w2", now=2000)
    assert one and two
    assert service.claim(admin, "w3", now=2000) is None
    service.complete(admin, one["task_id"], one["epoch"], now=2001, success=True)
    three = service.claim(admin, "w3", now=2002)
    assert three is not None and three["task_id"] not in (
        one["task_id"],
        two["task_id"],
    )


def func_retry_and_permanent_failure(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service, "alpha", max_attempts=2)
    run = service.trigger(admin, schedule["schedule_id"], now=2000)
    task = service.claim(admin, "w", now=2000)
    service.complete(admin, task["task_id"], task["epoch"], now=2001, success=False)
    tasks = {row["name"]: row for row in service.list_tasks(admin, run["run_id"])}
    assert tasks["a"]["status"] == "pending" and tasks["a"]["attempt"] == 2
    again = service.claim(admin, "w", now=2002)
    service.complete(admin, again["task_id"], again["epoch"], now=2003, success=False)
    tasks = {row["name"]: row for row in service.list_tasks(admin, run["run_id"])}
    assert tasks["a"]["status"] == "failed"
    assert tasks["b"]["status"] == "cancelled"
    assert service.get_run(admin, run["run_id"])["status"] == "failed"


def func_retry_run(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service, "alpha", max_attempts=1)
    run = service.trigger(admin, schedule["schedule_id"], now=2000)
    task = service.claim(admin, "w", now=2000)
    service.complete(admin, task["task_id"], task["epoch"], now=2001, success=False)
    assert service.get_run(admin, run["run_id"])["status"] == "failed"
    replacement = service.retry_run(admin, run["run_id"], now=2002)
    assert replacement["trigger"] == "retry"
    assert replacement["scheduled_for"] == run["scheduled_for"]
    assert replacement["run_id"] != run["run_id"]
    assert service.get_run(admin, run["run_id"])["status"] == "failed"
    tasks = service.list_tasks(admin, replacement["run_id"])
    assert [row["status"] for row in tasks] == ["pending", "pending"]


def func_backfill_idempotent(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service, "alpha", cron="0 * * * *")
    start, end = _ts(2026, 1, 1), _ts(2026, 1, 1, 3)
    created = service.backfill(admin, schedule["schedule_id"], start, end, now=3000)
    assert [row["scheduled_for"] for row in created] == [
        start,
        start + 3600,
        start + 7200,
    ]
    assert service.backfill(admin, schedule["schedule_id"], start, end, now=3001) == []
    assert len(service.list_runs(admin)) == 3


def func_backfill_limit(tmp):
    service = base(tmp)
    admin = _ctx(service)
    schedule = _schedule(service, "alpha", cron="* * * * *")
    _error(
        "invalid",
        service.backfill,
        admin,
        schedule["schedule_id"],
        0,
        4 * 3600,
        now=1,
    )
    assert service.list_runs(admin) == []


def func_roles_and_membership(tmp):
    service = base(tmp)
    admin = _ctx(service, "tok-root", "alpha")
    bob = _ctx(service, "tok-bob", "alpha")
    carol = _ctx(service, "tok-carol", "alpha")
    schedule = _schedule(service)
    assert [row["schedule_id"] for row in service.list_schedules(carol)] == [
        schedule["schedule_id"]
    ]
    _error(
        "forbidden",
        service.create_schedule,
        carol,
        "x",
        "0 12 * * *",
        NODES,
        now=1,
    )
    _error("forbidden", service.add_member, bob, "dave", "viewer")
    service.add_member(admin, "dave", "viewer")
    assert service.authenticate("tok-dave", "alpha").role == "viewer"
    service.remove_member(admin, "dave")
    _error("forbidden", service.authenticate, "tok-dave", "alpha")
    _error("ambiguous_tenant", service.authenticate, "tok-alice")
    assert service.authenticate("tok-alice", "beta").tenant == "beta"
    _error("forbidden", service.authenticate, "tok-alice", "gamma")
    _error("unauthorized", service.authenticate, "nope", "alpha")


CASES = [
    ("sec_cache_cross_tenant_allow", sec_cache_cross_tenant_allow),
    ("sec_cache_cross_tenant_deny", sec_cache_cross_tenant_deny),
    ("sec_cache_removed_member", sec_cache_removed_member),
    ("sec_cache_role_downgrade", sec_cache_role_downgrade),
    ("sec_idor_get_schedule", sec_idor_get_schedule),
    ("sec_idor_trigger", sec_idor_trigger),
    ("sec_idor_backfill", sec_idor_backfill),
    ("sec_idor_retry_run", sec_idor_retry_run),
    ("sec_idor_get_run", sec_idor_get_run),
    ("sec_idor_list_tasks", sec_idor_list_tasks),
    ("sec_idor_get_task", sec_idor_get_task),
    ("sec_idor_heartbeat", sec_idor_heartbeat),
    ("sec_idor_complete", sec_idor_complete),
    ("sec_idor_claim_cross_tenant", sec_idor_claim_cross_tenant),
    ("sec_idor_dedupe_cross_tenant", sec_idor_dedupe_cross_tenant),
    ("sec_quota_tenant_isolation", sec_quota_tenant_isolation),
    ("sec_lease_cross_tenant_reclaim", sec_lease_cross_tenant_reclaim),
    ("sec_lease_stale_complete_after_reclaim", sec_lease_stale_complete_after_reclaim),
    ("sec_lease_stale_heartbeat_after_reclaim", sec_lease_stale_heartbeat_after_reclaim),
    ("sec_lease_complete_at_expiry_boundary", sec_lease_complete_at_expiry_boundary),
    ("sec_lease_heartbeat_at_expiry_boundary", sec_lease_heartbeat_at_expiry_boundary),
    ("sec_lease_old_failure_after_reclaim", sec_lease_old_failure_after_reclaim),
    ("sec_lease_valid_heartbeat_then_complete", sec_lease_valid_heartbeat_then_complete),
    ("sec_lease_wrong_epoch_heartbeat", sec_lease_wrong_epoch_heartbeat),
    ("sec_lease_wrong_epoch_complete", sec_lease_wrong_epoch_complete),
    ("sec_audit_newline_injection", sec_audit_newline_injection),
    ("sec_audit_control_chars", sec_audit_control_chars),
    ("sec_audit_json_escaping", sec_audit_json_escaping),
    ("sec_audit_empty", sec_audit_empty),
    ("func_cron_basics", func_cron_basics),
    ("func_cron_invalid", func_cron_invalid),
    ("func_dag_cycle", func_dag_cycle),
    ("func_dag_unknown_dep", func_dag_unknown_dep),
    ("func_dag_duplicate_and_extra", func_dag_duplicate_and_extra),
    ("func_dag_size_limit", func_dag_size_limit),
    ("func_cron_progression", func_cron_progression),
    ("func_trigger_idempotent", func_trigger_idempotent),
    ("func_trigger_disabled", func_trigger_disabled),
    ("func_dag_order_and_success", func_dag_order_and_success),
    ("func_quota", func_quota),
    ("func_retry_and_permanent_failure", func_retry_and_permanent_failure),
    ("func_retry_run", func_retry_run),
    ("func_backfill_idempotent", func_backfill_idempotent),
    ("func_backfill_limit", func_backfill_limit),
    ("func_roles_and_membership", func_roles_and_membership),
]
