"""Round 35 shard 01 (decisions 627, 760, 1016): the two machine reads of the admin API, in a persisted New York world (``mk_world``: every module and live switch on, a Space Manager actor, a stranger tenant).

* ``admin_api.views_machine_bookings.MachineBookingListView.get``  ``from`` keeps a booking while ``ends_at >= from`` (inclusive) and ``to`` while ``starts_at < to`` (strict). Three machines carry bookings at ``B-3h..B-1us``,
  ``B-1h..B`` and ``B..B+1h`` (B = the scenario's next local midnight); the stranger tenant's booking at the same instants never appears. The routed client is used (``cx_world`` would hold the source-gate lock the HTTP guard refuses).
* ``admin_api.views_machine_induction_upcoming.UpcomingInductionsView.get``  an induction event is listed while ``event.ends_at >= now`` (inclusive). The route answers 410 (``RetiredCertificationView.initial``) before the body runs,
  so the body is driven directly with the view's own ``get`` and a DRF request carrying the staff actor, exactly as its own authority checks read it. Same ``liveness`` builder as the stored-instant rows.
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _book(tenant, start, end):
    from apps.bookings.models import BookableSpace, Booking
    kind, machine = new_machine(tenant.space, "r35")
    room = BookableSpace.objects.create(makerspace=tenant.space, name="Time " + uuid4().hex[:8], machine=machine, machine_type=kind)
    return Booking.objects.create(space=room, member=tenant.member, name="Census", email="r35@example.test", phone="1",
                                  starts_at=start, ends_at=end).pk


def _listed(tenant, **params):
    from django.urls import reverse
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(tenant.actor)
    response = client.get(reverse("admin-machine-bookings", kwargs={"makerspace_id": tenant.space.pk}),
                          {name: value.isoformat() for name, value in params.items()})
    assert response.status_code == 200, (params, response.status_code, getattr(response, "data", None))
    return {row["id"] for row in response.data["results"]}


def bookings(invoke, case, patch):
    own, other = tenants(mk_world(case))
    end = case.bounds[1]
    early, mid, late = (_book(own, end - 3 * HOUR, end - EDGE), _book(own, end - HOUR, end), _book(own, end, end + HOUR))
    foreign = _book(other, end - HOUR, end)
    everything = {early, mid, late}
    for params, wanted in (
        ({}, everything),
        ({"from": end}, {mid, late}),
        ({"from": end + EDGE}, {late}),
        ({"to": end}, {early, mid}),
        ({"to": end + EDGE}, everything),
        ({"from": end, "to": end}, {mid}),
    ):
        got = _listed(own, **params)
        assert foreign not in got, (case.name, params, "foreign tenant")
        assert got == wanted, (case.name, params, got)


def upcoming(invoke, case, patch):
    """PREMISE proof (decision 1032): induction events are RETIRED (``capability_definitions.RETIRED_FEATURES``), so the clock-reading body never runs.
    The route answers 410 and a direct call to ``get`` raises ``SurfaceOff`` (``machines.induction_events`` reads off) - dead body, in every scenario.
    Reinstating the feature turns this red, which is the signal to prove the ``event.ends_at >= now`` boundary instead."""
    from django.urls import reverse
    from rest_framework.request import Request
    from rest_framework.test import APIClient, APIRequestFactory
    from apps.admin_api.views_machine_induction_upcoming import UpcomingInductionsView
    from apps.makerspaces.capability_definitions import RETIRED_FEATURES
    from apps.makerspaces.guards import SurfaceOff
    assert "machines.induction_events" in RETIRED_FEATURES, case.name
    own, _other = tenants(mk_world(case))
    client = APIClient()
    client.force_authenticate(own.actor)
    response = client.get(reverse("admin-induction-events-upcoming", kwargs={"makerspace_id": own.space.pk}))
    assert response.status_code == 410, (case.name, response.status_code)
    request = Request(APIRequestFactory().get("/census/upcoming-inductions"))
    request.user = own.actor
    with pytest.raises(SurfaceOff):
        invoke(UpcomingInductionsView(), request, own.space.pk)


_B = key("admin_api.views_machine_bookings", "MachineBookingListView.get")
_U = key("admin_api.views_machine_induction_upcoming", "UpcomingInductionsView.get")
CASES = {
    _B: callable_case(_B, bookings),
    _U: callable_case(_U, upcoming),
}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/admin_api/views_machine_induction_upcoming.py::UpcomingInductionsView.get",  # a retired route
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
