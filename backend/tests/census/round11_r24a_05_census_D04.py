"""Round 24A shard 05 (decisions 627, 760, 898): integrations stamps and quiet-hour deferral.

* ``link_webhooks.link_webhook``  the payload's ``occurred_at`` is the absolute clock instant (ISO-8601 with its UTC offset), never a space-local rendering
* ``timing_dispatch.defer_log``   a message created inside the space's quiet window (``start <= local clock < end``, start inclusive) is deferred to the NEXT local ``end`` wall time (the real
                                  ``quiet_until`` / ``next_wall_time`` run); at ``start - 1us`` nothing is deferred. The oracle builds the local wall time with ``zoneinfo`` independently.
"""
from datetime import datetime, time, timedelta, UTC
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

NY = ZoneInfo("America/New_York")


def link_webhook(invoke, case, patch):
    from apps.integrations import fanout_jobs, link_webhooks as module
    from apps.integrations import dispatch_channels, notification_catalog
    from apps.makerspaces import platform, servability
    seen = []
    patch.setattr(fanout_jobs, "maybe_defer", lambda *a, **k: False)
    patch.setattr(servability, "is_servable", lambda space, **_more: True)
    patch.setattr(platform, "module_enabled", lambda space, name: True)
    patch.setattr(notification_catalog, "is_notification_enabled", lambda space, feature, channel: True)
    patch.setattr(dispatch_channels, "dispatch_channel", lambda **kw: seen.append(kw["payload"]))
    space = NS(pk=1)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        assert invoke(space, "event_loan_linked", event_id=3, request_id=4) is True, (case.name, at)
        assert seen[-1] == {"event_id": 3, "request_id": 4, "occurred_at": at.isoformat()}, (case.name, at)
        assert datetime.fromisoformat(seen[-1]["occurred_at"]) == at and seen[-1]["occurred_at"].endswith("+00:00")
    assert module.LINK_EVENTS


def defer_log(invoke, case, patch):
    from apps.integrations import quiet_hours, timing_dispatch
    from apps.integrations import delivery_sources
    from apps.operations import reminder_services
    world = mk_world(case)
    due, subjects = [], []
    policy = NS(channels=("webhook",), quiet_start=time(22), quiet_end=time(7))
    patch.setattr(quiet_hours, "feature_enabled", lambda space, name: True)
    patch.setattr(quiet_hours, "timing_policy", lambda space: policy)
    patch.setattr(timing_dispatch, "never_deferred", lambda stream, event: False)
    patch.setattr(delivery_sources, "digestible", lambda log: False)
    patch.setattr(timing_dispatch, "lease_save", lambda log, fields: None)
    patch.setattr(reminder_services, "schedule_reminders", lambda **kw: due.append(kw["due_at"]) or subjects.append(kw["subject"]))
    day = case.date
    quiet_start = datetime(day.year, day.month, day.day, 22, tzinfo=NY).astimezone(UTC)
    follow = day + timedelta(days=1)
    expected = datetime(follow.year, follow.month, follow.day, 7, tzinfo=NY).astimezone(UTC)
    for at, deferred in ((quiet_start - EDGE, False), (quiet_start, True)):
        log = NS(pk=7, makerspace=world.space, makerspace_id=world.space.pk, channel="webhook", feature="events", event="x", stream="s", recipient_id=None, error="", status="")
        due.clear()
        assert invoke(log, kind="webhook", now=at) is deferred, (case.name, at)
        if deferred:
            assert due == [expected] and log.status == "pending", (case.name, due, expected)  # the next local 07:00 (elapsed length differs across DST)
            assert log.error == f"deferred:webhook:{expected.isoformat()}"
        else:
            assert due == [] and log.status == "", (case.name, at)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.link_webhooks", "link_webhook", link_webhook),
    _case("integrations.timing_dispatch", "defer_log", defer_log),
))
DATABASE_CASES = set(CASES)
