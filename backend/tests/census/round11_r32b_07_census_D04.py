"""Round 32 lane B shard 07 (decisions 627, 760, 1016): LOCAL-day / LOCAL-month rows of the makerspaces reads (New York space, the five scenarios).

The clock (and the ``local_time`` module's own ``datetime``) sits at ``end - 1us`` (last instant of the local scenario day) and at ``end`` (the next local midnight).

* ``admin_api.views_financial_year._payload``  the current financial year is the one containing the space's LOCAL today (April start): oracle computed with ``zoneinfo``.
* ``makerspaces.lost_found_views.StaffItemListView.post``  an item logged without ``found_on`` is dated the space's local today.
* ``makerspaces.public_profile_card.public_memberships``  ``started_on`` is the LOCAL date of ``activated_at``.
* ``makerspaces.member_usage_service.machines``  usage hours are bucketed by the space's LOCAL month of ``started_at``.
"""
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from tests.census.round11_mk_world_census_D04 import freeze_module, mk_world
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")


def clocks(case, patch, at):
    from apps.makerspaces import local_time
    freeze(patch, at)
    freeze_module(patch, local_time, at)


def fy_payload(case, patch):
    from apps.admin_api.views_financial_year import _payload
    world = mk_world(case)
    end = case.bounds[1]
    for at, local in ((end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        clocks(case, patch, at)
        month = world.space.financial_year_start_month
        year = local.year if local.month >= month else local.year - 1
        start = date(year, month, 1)
        out = _payload(world.space)
        assert (out["current_start"], out["current_end"]) == (start, date(year + 1, month, 1) - timedelta(days=1)), (case.name, at, out["current_start"])


def lost_found(case, patch):
    from django.urls import reverse
    from rest_framework.test import APIClient

    from tests.makerspaces.l4_helpers import features_on
    world = mk_world(case)
    features_on(world.space, "lost_found")
    client = APIClient()
    client.force_authenticate(world.actor)
    url = reverse("admin-lost-found", kwargs={"makerspace_id": world.space.pk})
    end = case.bounds[1]
    for at, local in ((end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        clocks(case, patch, at)
        response = client.post(url, {"description": "Umbrella " + at.isoformat()}, format="json")
        assert response.status_code == 201, (case.name, response.status_code, getattr(response, "data", None))
        assert str(response.data["found_on"]) == local.isoformat(), (case.name, at, response.data["found_on"])


def memberships(case, patch):
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.public_profile_card import public_memberships
    world = mk_world(case)
    world.space.public_site_enabled = True
    world.space.save(update_fields=["public_site_enabled"])
    end = case.bounds[1]
    for at, local in ((end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        MakerspaceMembership.objects.filter(makerspace=world.space, user=world.member).update(activated_at=at)
        rows = public_memberships(world.member)
        assert [row["started_on"] for row in rows] == [local], (case.name, at, rows)


def usage(case, patch):
    from apps.machines.models import MachineUsageEntry
    from apps.makerspaces.member_usage_service import machines
    world = mk_world(case)
    _kind, machine = new_machine(world.space, "r32b")
    end = case.bounds[1]
    expected = {}
    for at in (end - EDGE, end):
        MachineUsageEntry.objects.create(machine=machine, member=world.member, started_at=at, hours=Decimal("1.00"))
        local = at.astimezone(NY)
        month = date(local.year, local.month, 1).isoformat()
        expected[month] = expected.get(month, Decimal(0)) + Decimal("1.00")
    rows = {row["period"]: Decimal(row["hours"]) for row in machines(world.space, world.member)["monthly"]["rows"]}
    assert rows == expected, (case.name, rows, expected)


CASES = {
    key("admin_api.views_financial_year", "_payload"): fy_payload,
    key("makerspaces.lost_found_views", "StaffItemListView.post"): lost_found,
    key("makerspaces.public_profile_card", "public_memberships"): memberships,
    key("makerspaces.member_usage_service", "machines"): usage,
}
DATABASE_CASES = set(CASES)
