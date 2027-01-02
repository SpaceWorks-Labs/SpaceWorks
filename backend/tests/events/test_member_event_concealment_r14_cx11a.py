"""481/494: missing events and concealed participant objects have one exact body."""
from uuid import uuid4

import pytest

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import command, model, send
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
MISSING = 2147483647
NOT_FOUND = {"detail": "Not found.", "code": "not_found"}


def role_cases(rows, kind):
    role = rows["volunteer"]
    if kind == "mentor":
        role = model("EventRoleAssignment").objects.create(event=rows["event"],
            makerspace=rows["space"], member=rows["membership"].user, role="mentor", state="applied")
    target = {"assignment_id": role.pk}
    return [("member-role-application-" + suffix, method, target, command())
            for suffix, method in (("detail", "get"), ("detail", "patch"), ("submit", "post"),
                ("withdraw", "post"), ("date-review", "post"), ("decline", "post"), ("export", "get"))]


def shift_cases(rows):
    return [("member-shift-apply", "post", {"shift_id": rows["shift"].pk},
             command(role_assignment_id=rows["volunteer"].pk)),
            *[("member-shift-signup-" + suffix, method, {"signup_id": rows["signup"].pk}, command())
              for suffix, method in (("detail", "get"), ("withdraw", "post"),
                  ("check-in", "post"), ("check-out", "post"))]]


def mentoring_cases(rows):
    slot = model("EventShift").objects.create(event=rows["event"], makerspace=rows["space"],
        posting=rows["posting"], task="Private office hours", mentor_assignment=rows["role"],
        kind="office_hours", starts_at=rows["event"].starts_at,
        ends_at=rows["event"].ends_at, signup_deadline=rows["event"].starts_at)
    booking = model("OfficeHoursBooking").objects.create(event=rows["event"], makerspace=rows["space"],
        slot=slot, team=rows["team"], booked_by=rows["membership"].user,
        mentor_assignment=rows["role"], operation_uuid=uuid4())
    return [("member-help-topics", "get", {}, {}),
            ("member-help-collection", "get", {}, {}),
            ("member-office-hours-list", "get", {}, {}),
            ("member-office-hours-booking-list", "get", {}, {}),
            ("member-help-collection", "post", {}, command(0, team_id=rows["team"].pk,
                type_key=rows["help_type"].key, summary="Private question")),
            *[("member-help-" + suffix, method, {"help_id": rows["help"].pk}, command())
              for suffix, method in (("detail", "get"), ("comments", "get"), ("comments", "post"),
                  ("cancel", "post"), ("reopen", "post"))],
            ("member-office-hours-booking-create", "post", {"slot_id": slot.pk},
                command(team_id=rows["team"].pk)),
            ("member-office-hours-booking-cancel", "post", {"booking_id": booking.pk}, command())]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("group", ["volunteer", "mentor", "shifts", "mentoring"])
def test_missing_events_match_concealed_member_objects_before_off_and_after_restore(native, group):
    space, _, _, rows = world(native)
    owner = member_client(rows["membership"].user, native)
    outsider = member_client(make_member(space, username="r14-unrelated"), native)
    if group in ("volunteer", "mentor"):
        cases = role_cases(rows, group)
    else:
        cases = shift_cases(rows) if group == "shifts" else mentoring_cases(rows)
    if group == "mentoring":
        rows["event"].is_public = False
        rows["event"].save(update_fields=["is_public"])
    feature = "events.volunteering" if group in ("volunteer", "shifts") else "events.mentoring"
    before = domain_snapshot()
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk}

    for key in ("events", feature):
        switched = None
        for enabled in (True, False, True):
            if not enabled:
                switched = disable(space, key)
            elif switched is not None:
                restore(space, *switched)
            for route, method, target, body in cases:
                addressed = {**kwargs, **target}
                with no_domain_writes():
                    concealed = send(outsider, route, addressed, body, method)
                    assert response_pair(concealed) == (404, "not_found"), (group, route, key, enabled)
                    assert concealed.json() == NOT_FOUND
                    for probe in (owner, outsider):
                        missing = send(probe, route, {**addressed, "pk": MISSING}, body, method)
                        assert response_pair(missing) == (404, "not_found"), (group, route, key, enabled)
                        assert (missing.status_code, missing.json()) == (
                            concealed.status_code, concealed.json())
            assert domain_snapshot() == before
