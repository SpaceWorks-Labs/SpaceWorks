"""Round 27 shard 07 (decisions 627, 760, 996): the organization hours bank period is the TENANT's local month / year.

PRODUCT DEFECT FIXED (decision 627): ``organization_hours.period_key`` / ``period_ends_at`` read the instant in UTC, so a booking made at 23:30 on the last local day of a month in New
York (04:30Z the next day) drew from NEXT month's pool and the "period ends" figure was UTC midnight, not the space's. Both now take the makerspace and use its wall clock
(``makerspaces.local_time``); ``makerspace=None`` keeps the legacy UTC reading for tenant-less callers. The proofs below FAIL on the old UTC code in the month-end and year-end scenarios.

* ``organization_hours_admin.state``   ``period_key`` / ``period_ends_at`` at ``end - 1us`` (the last local microsecond of the scenario day) and at ``end`` (the next local day)
* ``organization_hours.quote_allowance``  the quote's ``period_key`` / ``term_ends_at`` for a booking starting at those instants (a booking draws from the period its START falls in)
* ``organization_hours_admin.adjust``  the ledger row's ``period_key`` is the local period of the call instant (clock frozen at the same two instants)
"""
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")


def bank_world(case, period):
    from apps.bookings import organization_hours_admin as service
    from apps.organizations.models import Organization, OrganizationMakerspace
    world = seed_world(case.now)
    org = Organization.objects.create(name="Census org", slug="census-" + world.space.slug)
    OrganizationMakerspace.objects.create(organization=org, makerspace=world.space, relationship="affiliate")
    service.update_allowance(world.space, org, world.actor, allowance_minutes=600, period=period)
    return world, org


def expected(period, at):
    """Independent oracle from ``zoneinfo``: the local period key and the UTC instant of the next local first-of-period midnight."""
    local = at.astimezone(NY)
    if period == "monthly":
        key_, nxt = f"{local:%Y-%m}", date(local.year + (local.month == 12), local.month % 12 + 1, 1)
    else:
        key_, nxt = f"{local:%Y}", date(local.year + 1, 1, 1)
    return key_, datetime(nxt.year, nxt.month, nxt.day, tzinfo=NY).astimezone(UTC).isoformat()


def probes(case):
    end = case.bounds[1]
    return (end - EDGE, end)


def state(invoke, case, patch):
    for period in ("monthly", "yearly"):
        world, org = bank_world(case, period)
        for at in probes(case):
            got = invoke(world.space, org, at)
            wanted_key, wanted_end = expected(period, at)
            assert (got["period_key"], got["period_ends_at"]) == (wanted_key, wanted_end), (case.name, period, at, got["period_key"], got["period_ends_at"])


def quote(invoke, case, patch):
    from apps.bookings.models import BookableSpace
    for period in ("monthly", "yearly"):
        world, org = bank_world(case, period)
        world.space.enabled_features = sorted(set(world.space.enabled_features) | {"bookings.organization_bookings"})
        world.space.save(update_fields=["enabled_features"])
        room = BookableSpace.objects.create(makerspace=world.space, name="Census room", approval_mode="instant")
        for at in probes(case):
            got = invoke(world.space, room, org, {"starts_at": at})
            assert got is not None, (case.name, period, at, "bank not applied")
            assert (got["period_key"], got["term_ends_at"]) == expected(period, at), (case.name, period, at, got["period_key"], got["term_ends_at"])


def adjust(invoke, case, patch):
    from apps.bookings.models_organization_hours import OrganizationHoursLedger
    for period in ("monthly", "yearly"):
        world, org = bank_world(case, period)
        for at in probes(case):
            freeze(patch, at)
            row = invoke(world.space, org, world.actor, entry="grant", minutes=10, reason="census")
            assert OrganizationHoursLedger.objects.get(pk=row.pk).period_key == expected(period, at)[0], (case.name, period, at)


_A, _H = "bookings.organization_hours_admin", "bookings.organization_hours"
CASES = {key(_A, "state"): callable_case(key(_A, "state"), state), key(_A, "adjust"): callable_case(key(_A, "adjust"), adjust),
         key(_H, "quote_allowance"): callable_case(key(_H, "quote_allowance"), quote)}
DATABASE_CASES = set(CASES)
