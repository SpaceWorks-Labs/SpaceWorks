"""Round 28 shard 13 (decisions 627, 760): event equipment lending on the ``tests/events/test_event_equipment_desk`` journeys (real kit issue, real event-linked loan), New York space.

A loan issued for an event is due back at an instant; it is OVERDUE strictly after it (``return_due_at < now``), never at the instant itself.

* ``equipment_desk.staff_desk``        the desk summary counts the loan overdue only once ``now > return_due_at``
* ``equipment_desk.member_equipment``  the member's own view flags the same loan ``overdue`` at the same strict boundary
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _out(case, slug, *, member=False):
    from apps.hardware_requests.models import HardwareRequest
    from apps.makerspaces.models import Makerspace
    from tests.events.test_event_equipment_desk import _enable, _event, _link, _register
    from tests.kit_helpers import issue_kit, kit_setup
    data = kit_setup(slug, product_kit=False)
    _enable(data.space, "public_inventory")
    Makerspace.objects.filter(pk=data.space.pk).update(timezone="America/New_York")
    data.space.refresh_from_db()
    event = _event(data.space)
    registration = _register(event, data.borrower) if member else None
    _link(data.space, data.request, event, registration)
    issue_kit(data)
    HardwareRequest.objects.filter(pk=data.request.pk).update(return_due_at=case.bounds[1])
    return data, event, registration


def staff_desk(invoke, case, patch):
    end = case.bounds[1]
    data, event, _ = _out(case, "r28-desk-" + case.name)
    for at, overdue in zip((end - EDGE, end, end + EDGE), (0, 0, 1), strict=True):
        freeze(patch, at)
        _, groups, summary = invoke(data.actor, data.space.pk, event.pk)
        assert [row.pk for row in groups["out"]] == [data.request.pk] and summary["out"] == 1, (case.name, at)
        assert summary["overdue"] == overdue, (case.name, at, summary)


def member_equipment(invoke, case, patch):
    end = case.bounds[1]
    data, event, registration = _out(case, "r28-mem-" + case.name, member=True)
    for at, overdue in zip((end - EDGE, end, end + EDGE), (False, False, True), strict=True):
        freeze(patch, at)
        got = invoke(data.borrower, data.space, registration.pk)
        rows = got["requests"] if isinstance(got, dict) else got[1]["requests"]
        assert [row["overdue"] for row in rows] == [overdue], (case.name, at, rows)


CASES = {
    key("events.equipment_desk", "staff_desk"): callable_case(key("events.equipment_desk", "staff_desk"), staff_desk),
    key("events.equipment_desk", "member_equipment"): callable_case(key("events.equipment_desk", "member_equipment"), member_equipment),
}
DATABASE_CASES = set(CASES)
