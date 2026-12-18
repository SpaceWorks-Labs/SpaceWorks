"""Round 11 round-9 shard 02 (decision 832): absolute-duration writers and the minute rate window.

Shape: a function stamps ``now + <fixed duration>`` (a TTL, a grace, a next-due) or floors ``now`` to the minute. None of
them may follow the space's New York calendar: across the five scenarios an hour-aligned wall-clock add would land an hour
away from the absolute one on the DST days, so the oracle is ``clock + timedelta(...)`` on aware UTC instants, built here
from literals and the configured TTL, never from the function under test.  The clock is frozen at the local day START, at
``end - 1us`` and at ``end`` of each scenario.

* ``cloud_jobs.tick_policy.consume_rate``  the rate bucket is the UTC minute: ``end - 1us`` still sits in the previous
  minute window, ``end`` opens a new one (hits reset to 1) and ``end + 1us`` keeps counting inside it
* ``accounts.security_alerts.create``  ``expires_at = now + SECURITY_ALERT_LINK_TTL_DAYS`` days
* ``encryption.publishable_keys.rotate_publishable_key``  the retired key stays valid for the configured grace hours
* ``cloud_jobs.journal.finish``  a completed task is next due ``task.minutes`` after it finished
* ``makerspaces.storage_reservations.reserve``  a quota reservation lapses ``ttl`` seconds after it was taken
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from django.conf import settings
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.scenarios_census_D04 import EDGE, key


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def clocks(case):
    start, end = case.bounds
    return (start, end - EDGE, end)


def consume_rate(invoke, case, patch):
    from apps.operations.models_cloud_jobs import CloudTickRateWindow
    end = case.bounds[1]
    minute = timedelta(minutes=1)
    for name, authenticated in (("authenticated", True), ("ingress", False)):
        CloudTickRateWindow.objects.all().delete()
        for at, window, hits in ((end - EDGE, end - minute, 1), (end, end, 1), (end + EDGE, end, 2)):
            freeze(patch, at)
            invoke(authenticated=authenticated)
            row = CloudTickRateWindow.objects.get(key=name)
            assert (row.window, row.hits) == (window, hits), (case.name, name, at)


def alert_ttl(invoke, case, patch):
    from apps.accounts.models_login_risk import ALERT_KINDS
    world = mk_world(case)
    patch.setattr("apps.integrations.security_purpose.queue", lambda *args, **kwargs: None)
    ttl = timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS)
    for at in clocks(case):
        freeze(patch, at)
        row = invoke(world.member, ALERT_KINDS[0])
        assert (row.sent_at, row.expires_at) == (at, at + ttl), (case.name, at)


def rotate_key(invoke, case, patch):
    from apps.encryption.models_rotation import RetiredPublishableKey
    world = mk_world(case)
    grace = timedelta(hours=settings.PUBLISHABLE_KEY_ROTATION_GRACE_HOURS)
    for at in clocks(case):
        freeze(patch, at)
        _new, valid_until = invoke(world.actor, world.space)
        assert valid_until == at + grace, (case.name, at)
        assert RetiredPublishableKey.objects.filter(makerspace=world.space, valid_until=at + grace).count() == 1


def finish_task(invoke, case, patch):
    from apps.operations.models_cloud_jobs import CloudTaskState
    task = SimpleNamespace(key="r9-" + uuid4().hex[:12], minutes=1440)
    for at in clocks(case):
        freeze(patch, at)
        row = CloudTaskState.objects.create(key=task.key + str(at.timestamp()), token=uuid4(), generation=1,
                                            status="running", last_attempt_at=at, heartbeat_at=at)
        invoke(row, SimpleNamespace(key=row.key, minutes=task.minutes), status="completed")
        row.refresh_from_db()
        assert (row.last_completed_at, row.next_due_at) == (at, at + timedelta(minutes=task.minutes)), (case.name, at)


def reserve_quota(invoke, case, patch):
    world = mk_world(case)
    ttl = 3 * 86400
    for at in clocks(case):
        freeze(patch, at)
        object_key = "r9/" + uuid4().hex
        row = invoke(world.space.pk, object_key, 1024, bucket="census", staging_key="staging/" + object_key, ttl=ttl)
        assert row.expires_at == at + timedelta(seconds=ttl), (case.name, at)


_TABLE = (
    ("operations.cloud_jobs.tick_policy", "consume_rate", consume_rate),
    ("accounts.security_alerts", "create", alert_ttl),
    ("encryption.publishable_keys", "rotate_publishable_key", rotate_key),
    ("operations.cloud_jobs.journal", "finish", finish_task),
    ("makerspaces.storage_reservations", "reserve", reserve_quota),
)
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in _TABLE}
DATABASE_CASES = set(CASES)
