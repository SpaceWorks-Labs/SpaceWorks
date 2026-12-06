"""Round 24A shard 20 (decisions 627, 760, 898): notification digest release time.

``notification_outbox.emit`` releases a digest envelope at the NEXT local wall-clock ``digest_at`` of the space (real ``next_wall_time``): before the local 08:00 it is the same day, from 08:00 on it is the
next day, whatever the UTC date or the elapsed length of the local day (spring / fall DST) is. The oracle builds the local wall time with ``zoneinfo`` independently.
"""
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22a_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

NY = ZoneInfo("America/New_York")


def _next_eight(at):
    local = at.astimezone(NY)
    candidate = datetime(local.year, local.month, local.day, 8, tzinfo=NY).astimezone(UTC)
    if candidate <= at:
        following = local.date() + timedelta(days=1)
        candidate = datetime(following.year, following.month, following.day, 8, tzinfo=NY).astimezone(UTC)
    return candidate


def emit(invoke, case, patch):
    from apps.integrations import notification_money_timing, notification_resolution, quiet_hours
    from apps.makerspaces import platform
    patch.setattr(notification_money_timing, "digest", lambda *a, **k: False)
    patch.setattr(platform, "feature_enabled", lambda space, name: True)
    patch.setattr(notification_resolution, "selected_policy", lambda delivery: (["email"], None))
    patch.setattr(quiet_hours, "timing_policy", lambda space: NS(digest_at=time(8)))
    end = case.bounds[1]
    local_eight = datetime(case.date.year, case.date.month, case.date.day, 8, tzinfo=NY).astimezone(UTC)
    for at in (local_eight - timedelta(microseconds=1), local_eight, end - timedelta(microseconds=1), end):
        world = mk_world(case)
        freeze(patch, at)
        envelope = invoke(makerspace=world.space, recipient=world.member, feature="events", stream="member", event="census_digest", audience="member", dedup_key="census-" + str(at.timestamp()) + str(world.space.pk),
                          source_kind="census.source", source_id="1", timing_policy="digest")
        assert envelope.available_at == _next_eight(at), (case.name, at, envelope.available_at)  # next LOCAL 08:00 (inclusive at 08:00 sharp)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.notification_outbox", "emit", emit),))
DATABASE_CASES = set(CASES)
