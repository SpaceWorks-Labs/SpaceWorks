"""Round 15 lane A shard 13 (decisions 760, 898): filters and reports that compare a stored instant with a window edge.

* ``forms_schema.profile_fields.normalize_dob``  a date of birth equal to ``today`` is valid, the day after is refused
* ``bookings.queue_filters.queue_window``  ``upcoming`` keeps ``ends_at >= now``, ``past`` keeps ``ends_at < now`` (the row's own end instant is the edge)
* ``hardware_requests.queue_filters.RequestQueueFilter._due``  ``overdue=true`` keeps ``return_due_at < now``
* ``hardware_requests.queue_filters.RequestQueueFilter._created_range``  ``created_after`` is the space's LOCAL midnight (inclusive), ``created_before`` the next local midnight (exclusive)
* ``evidence.reports._live_buckets``  a photo is counted for ``[start, end)`` of the range: ``created_at >= start`` and ``created_at < end``;
  no longer a D04 operation since decision 2082 (it reads no clock), so ``tests/evidence/test_report_bucket_boundaries_r2.py`` runs this proof

Rows are real persisted rows of a fresh tenant; the verdict is the membership of THIS row in the real function's result.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r14_world_census_D04 import born
from tests.census.round11_r5_world_census_D04 import freeze, make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def dob(invoke, case, patch):
    from apps.forms_schema.profile_fields import ProfileValueError
    today = case.date
    assert invoke(today.isoformat(), today=today) == today.isoformat(), case.name
    try:
        invoke((today + timedelta(days=1)).isoformat(), today=today)
    except ProfileValueError:
        return
    raise AssertionError((case.name, "tomorrow accepted"))


def _booking(tenant, end):
    from apps.bookings.models_spaces import BookableSpace
    room = fill(BookableSpace, tenant.ctx, makerspace=tenant.space, name="Census room")
    return make("apps.bookings.models.Booking", "ends_at", space=room, starts_at=lambda t, v: v - HOUR, status="confirmed",
                name="Census booker", email="census-booker@example.test")(tenant, end)


def window(invoke, case, patch):
    from apps.bookings.models import Booking
    end = case.bounds[1]
    for name, mode in (("upcoming", (True, True, False)), ("past", (False, False, True))):
        own = tenants(mk_world(case))[0]
        row = _booking(own, end)
        for at, present in zip((end - EDGE, end, end + EDGE), mode, strict=True):
            freeze(patch, at)
            got = set(invoke(Booking.objects.filter(pk=row.pk), own.space.pk, name).values_list("pk", flat=True))
            assert (row.pk in got) is present, (name, case.name, at)


def overdue(invoke, case, patch):
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.queue_filters import RequestQueueFilter
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    row = make("apps.hardware_requests.models.HardwareRequest", "return_due_at")(own, end)
    view = NS(kwargs={"makerspace_id": own.space.pk})
    for at, present in zip((end - EDGE, end, end + EDGE), (False, False, True), strict=True):
        freeze(patch, at)
        got = set(invoke(RequestQueueFilter(), HardwareRequest.objects.filter(pk=row.pk), {"overdue": "true"}, view).values_list("pk", flat=True))
        assert (row.pk in got) is present, (case.name, at)


def created_range(invoke, case, patch):
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.queue_filters import RequestQueueFilter
    start, end = case.bounds
    own = tenants(mk_world(case))[0]
    view = NS(kwargs={"makerspace_id": own.space.pk})
    day = case.date.isoformat()
    maker = born("apps.hardware_requests.models.HardwareRequest", "created_at")
    for param, edges in (("created_after", ((start - EDGE, False), (start, True))), ("created_before", ((end - EDGE, True), (end, False)))):
        for instant, present in edges:
            row = maker(own, instant)
            got = set(invoke(RequestQueueFilter(), HardwareRequest.objects.filter(pk=row.pk), {param: day}, view).values_list("pk", flat=True))
            assert (row.pk in got) is present, (param, case.name, instant)


def live_buckets(invoke, case, patch):
    start, end = case.bounds
    own = tenants(mk_world(case))[0]
    maker = born("apps.evidence.models.EvidencePhoto", "created_at", evidence_type="issue")
    for instant in (start - EDGE, start, end - EDGE, end):
        maker(own, instant)
    # Of the four photos born around the range edges only the one AT the start and the one just before the end are inside [start, end).
    total = invoke(own.space.pk, (start, end), None)
    assert sum(values["created_count"] for values in total.values()) == 2, case.name


_F, _B, _H, _E = "forms_schema.profile_fields", "bookings.queue_filters", "hardware_requests.queue_filters", "evidence.reports"
CASES = {
    key(_F, "normalize_dob"): callable_case(key(_F, "normalize_dob"), dob),
    key(_B, "queue_window"): callable_case(key(_B, "queue_window"), window),
    key(_H, "RequestQueueFilter._due"): callable_case(key(_H, "RequestQueueFilter._due"), overdue),
    key(_H, "RequestQueueFilter._created_range"): callable_case(key(_H, "RequestQueueFilter._created_range"), created_range),
}
DATABASE_CASES = set(CASES)
