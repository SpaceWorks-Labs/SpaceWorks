"""Round 36, shard 07 (decisions 627, 760, 1016): the last two D04 operations, outside every lane's app list (``config/``).

* ``config.control_dashboard.dashboard_callback``  forwards ONE ``timezone.now()`` to ``control_attention.attention_items``; the three windows that make a row count are the ones
  ``tests/control_restructure_local/test_control_catalog`` renders through the home page: a network is "blocked now" while ``blocked_until > now`` (strict), a message is "stuck" once
  ``created_at < now - 30 min`` (strict), a failed restore drill counts for ``started_at >= now - 30 days`` (inclusive). All elapsed durations on absolute instants: probed to the microsecond around the
  scenario's New York day end, with the real rows (``IPAutoBlock``, ``EmailLog`` pending, ``RestoreDrillReport`` failed) and the callback called as the admin index calls it
* ``config.cloud_database.locks.session_locks``   the only clock is the MONOTONIC bounded wait: ``deadline = monotonic() + timeout``; a held key is retried with ``sleep(min(0.05, deadline - now))`` and the wait
  gives up with ``SessionLost`` exactly when ``monotonic() >= deadline`` (inclusive). Not a wall-clock or calendar rule, so it is scenario-independent; proven against a REAL competing PostgreSQL session holding
  the advisory key (``tests/cloud/database/test_retained_sessions.competing_connection``) with ``locks.time`` replaced by a controllable clock
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.test import RequestFactory

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

MINUTE = timedelta(minutes=1)


def dashboard(invoke, case, patch):
    from apps.accounts.models_ip_access import IPAutoBlock
    from apps.backup.models_drill import RestoreDrillReport
    from apps.integrations.models_email import EmailLog
    from tests.return_helpers import make_space
    end = case.bounds[1]
    space = make_space("r36-dash-" + case.name.replace("_", "-"))
    IPAutoBlock.objects.create(network="203.0.113.0/24", ip_key="k" * 64, blocked_until=end)
    RestoreDrillReport.objects.create(makerspace=space, makerspace_id_snapshot=space.pk, archive_id_snapshot="00000000-0000-0000-0000-000000000001",
                                      outcome="failed", error_code="drill_failed", started_at=end)
    stuck = EmailLog.objects.create(to_email="r36@example.test", subject="Hi", text_body="x", status="pending")
    EmailLog.objects.filter(pk=stuck.pk).update(created_at=end)

    def count(label, at):
        freeze(patch, at)
        request = RequestFactory().get("/control/")
        context = invoke(request, {})
        assert context["control_home"] is True, (case.name, at)
        return sum(item["count"] for item in context["control_attention"] if str(item["label"]) == label)
    blocked, drills, messages = "Networks blocked now", "Restore drills failed in the last 30 days", "Messages stuck for more than 30 minutes"
    assert [count(blocked, end - EDGE), count(blocked, end), count(blocked, end + EDGE)] == [1, 0, 0], case.name
    assert [count(drills, end + 30 * 24 * 60 * MINUTE), count(drills, end + 30 * 24 * 60 * MINUTE + EDGE)] == [1, 0], case.name
    assert [count(messages, end + 30 * MINUTE), count(messages, end + 30 * MINUTE + EDGE)] == [0, 1], case.name


def session_lock(invoke, case, patch):
    import psycopg2  # noqa: F401 - the competing session below is a real second backend
    from config.cloud_database import locks
    from config.cloud_database.session import SessionLost
    from tests.cloud.database.test_retained_sessions import competing_connection
    pair = (736_201, 36)
    clock, slept = NS(now=0.0), []
    near = 0.5 - 2 ** -20  # binary-exact instants: one tick below the deadline

    def sleep(seconds):
        slept.append(seconds)
        clock.now = near if len(slept) == 1 else 0.5  # 1st wait ends one tick short of the deadline, the 2nd exactly on it
    patch.setattr(locks, "time", NS(monotonic=lambda: clock.now, sleep=sleep))
    other = competing_connection()
    try:
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s, %s)", list(pair))
        try:
            with invoke([pair], timeout=0.5):
                raised = False
        except SessionLost:
            raised = True
        assert raised, (case.name, "a held key gives up once monotonic() >= deadline")
        assert slept == [0.05, 2 ** -20], (case.name, slept)  # sleep(min(0.05, deadline - now)): a full tick, then the 2 ** -20 left
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s, %s)", list(pair))
        clock.now, slept[:] = 0.0, []
        with invoke([pair], timeout=0.5) as pin:  # a free key is taken at once: no wait at all
            pin.assert_valid()
        assert slept == [], (case.name, slept)
    finally:
        other.close()


_K = (("config.control_dashboard", "dashboard_callback", dashboard), ("config.cloud_database.locks", "session_locks", session_lock))
CASES = {"config/" + module.removeprefix("config.").replace(".", "/") + ".py::" + name: None for module, name, _fn in _K}
CASES = {k: callable_case(k, fn) for k, (_m, _n, fn) in zip(CASES, _K)}
TRANSACTIONAL_CASES = frozenset({"config/cloud_database/locks.py::session_locks"})
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "config/control_dashboard.py::dashboard_callback",  # dashboard_callback.read_attention
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
