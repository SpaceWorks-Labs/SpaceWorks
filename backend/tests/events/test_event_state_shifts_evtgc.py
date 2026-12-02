"""EVT-GAP-C: staff shift-signup commands (approve, withdraw, check-in, check-out, verify and adjust hours) by event state.

The shift workflow reads the signup, its attendance row and the shift window, never `Event.status`, so a published, a
cancelled and a completed event all take the same exact transitions (decision 1172). Approving needs the shift to be in the
future (`shift_closed` otherwise); withdrawing after work has started is refused 409 `work_locked`; hours need a second person.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import command, model, prepare_admission, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
VARIANTS = [("published", False), ("cancelled", False), ("completed", True)]


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    prepare_admission(rows)
    event, volunteer = rows["event"], rows["volunteer"]
    volunteer.state, volunteer.consent_revision = "approved", 1
    volunteer.save(update_fields=["state", "consent_revision"])
    event.status = status
    event.save(update_fields=["status"])
    return space, client, rows, event, rows["signup"], rows["shift"]


def _move_shift(shift, ended):
    now = timezone.now()
    start, end = (now - timedelta(hours=3), now - timedelta(hours=1)) if ended else (now - timedelta(hours=1), now + timedelta(hours=1))
    type(shift).objects.filter(pk=shift.pk).update(signup_deadline=start - timedelta(hours=1), starts_at=start, ends_at=end)
    shift.refresh_from_db()
    return start, end


@pytest.mark.parametrize("status,ended", VARIANTS)
def test_approve_checkin_checkout_verify_and_adjust_apply_in_every_event_state(status, ended):
    space, client, rows, event, signup, shift = _world(status)

    def call(name, **body):
        signup.refresh_from_db()
        response = send(client, "admin-shift-signup-" + name, {"pk": event.pk, "signup_id": signup.pk},
                        command(signup.version, **body))
        return response

    def ok(name, **body):
        response = call(name, **body)
        assert response_pair(response) == (200, None), (name, response.data)
        signup.refresh_from_db()
        return response

    ok("approve")
    assert (signup.state, signup.approved_by_id) == ("approved", rows["role"].member_id)
    attendance = model("EventShiftAttendance").objects.get(signup=signup)
    assert attendance.state == "scheduled"
    start, end = _move_shift(shift, ended)
    desk = {"occurred_at": (start + timedelta(minutes=5)).isoformat(), "reason": "EVTGC desk correction"} if ended else {}
    ok("check-in", **desk)
    attendance.refresh_from_db()
    assert attendance.state == "checked_in" and attendance.source == "staff"
    locked = call("withdraw")
    assert response_pair(locked) == (409, "work_locked"), locked.data
    done = ({"occurred_at": (end - timedelta(minutes=10)).isoformat(), "reason": "EVTGC desk correction",
             "break_minutes": 5} if ended else {})
    ok("check-out", **done)
    attendance.refresh_from_db()
    assert attendance.state == "checked_out"
    hours = model("EventContributionHours").objects.get(signup=signup)
    assert hours.state == "pending"
    if ended:
        assert hours.minutes == int((end - timedelta(minutes=10) - (start + timedelta(minutes=5))).total_seconds() // 60) - 5
    ok("verify-hours")
    hours.refresh_from_db()
    assert hours.state == "verified"
    ok("adjust-hours", minutes=30, reason="EVTGC adjusted at the desk")
    hours.refresh_from_db()
    assert (hours.state, hours.minutes) == ("adjusted", 30)
    kinds = list(model("EventContributionHoursEntry").objects.filter(hours=hours).order_by("pk").values_list("kind", "minutes"))
    assert [k for k, _ in kinds] == ["verified", "adjusted"] and kinds[-1][1] == 30


@pytest.mark.parametrize("status,ended", VARIANTS)
def test_staff_withdraw_of_an_approved_signup_applies_before_work_starts(status, ended):
    _space, client, _rows, event, signup, _shift = _world(status)
    approved = send(client, "admin-shift-signup-approve", {"pk": event.pk, "signup_id": signup.pk}, command(1))
    assert response_pair(approved) == (200, None), approved.data
    signup.refresh_from_db()
    withdrawn = send(client, "admin-shift-signup-withdraw", {"pk": event.pk, "signup_id": signup.pk}, command(signup.version))
    assert response_pair(withdrawn) == (200, None), withdrawn.data
    signup.refresh_from_db()
    assert signup.state == "withdrawn"
    again = send(client, "admin-shift-signup-withdraw", {"pk": event.pk, "signup_id": signup.pk}, command(signup.version))
    assert response_pair(again) == (409, "invalid_transition"), again.data
