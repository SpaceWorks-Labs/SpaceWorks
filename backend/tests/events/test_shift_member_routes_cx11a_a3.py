"""A3 real shift applications, self attendance and owner-only signup reads."""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import (
    audit, command, cycle, empty_projection, member_foreign, model, personal, staff_world, switches,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["apply", "list", "signup-list", "signup-detail", "signup-withdraw",
                                      "signup-check-in", "signup-check-out"])
def test_shift_surface_keeps_signup_attendance_hours_and_refuses_disabled_effect(operation, native):
    space, _, _, rows = staff_world(native)
    event, posting, role, shift, signup = (rows[key] for key in ("event", "posting", "volunteer", "shift", "signup"))
    actor, client = rows["membership"].user, personal(rows, native)
    posting.state = "open"
    posting.save(update_fields=["state"])
    if operation == "apply":
        actor = make_member(space, username="a3-shift-applicant")
        client = member_client(actor, native)
        role = model("EventRoleAssignment").objects.create(event=event, makerspace=space, member=actor,
            posting=posting, role="volunteer", state="approved", consent_revision=rows["config"].coc_revision)
    kwargs, method, body = {"makerspace_id": space.pk, "pk": event.pk}, "get", {}
    route = "member-shift-" + operation
    if operation == "apply":
        kwargs["shift_id"], method, body = shift.pk, "post", command(role_assignment_id=role.pk)
    elif operation.startswith("signup") and operation != "signup-list":
        kwargs["signup_id"] = signup.pk
        if operation != "signup-detail":
            method, body = "post", command()
    if operation in ("signup-check-in", "signup-check-out"):
        now = timezone.now()
        event.starts_at = now - timedelta(hours=1)
        event.save(update_fields=["starts_at"])
        shift.starts_at, shift.ends_at = now - timedelta(minutes=30), now + timedelta(minutes=30)
        shift.signup_deadline = shift.starts_at
        shift.save(update_fields=["starts_at", "ends_at", "signup_deadline"])
        signup.state = "approved"
        signup.save(update_fields=["state"])
        attendance = model("EventShiftAttendance").objects.create(event=event, makerspace=space,
            signup=signup, state="checked_in" if operation.endswith("out") else "scheduled",
            checked_in_at=now - timedelta(minutes=20) if operation.endswith("out") else None)
    role.consent_revision = rows["config"].coc_revision
    role.save(update_fields=["consent_revision"])
    initial_registration = (rows["registration"].pk, rows["registration"].status)

    def inspect(response):
        if operation in ("list", "signup-list"):
            expected = shift.pk if operation == "list" else signup.pk
            assert (response.data["count"], [r["id"] for r in response.data["results"]]) == (1, [expected])
        else:
            saved = model("EventShiftSignup").objects.get(pk=response.data["id"], member=actor, event=event)
            assert saved.shift_id == shift.pk
            state = "withdrawn" if operation == "signup-withdraw" else "approved" if "check-" in operation else "applied"
            assert (saved.state, response.data["state"], saved.version) == (state, state,
                1 if operation in ("apply", "signup-detail") else 2)
            if operation != "signup-detail":
                action = "apply" if operation == "apply" else operation.removeprefix("signup-").replace("-", "_")
                assert audit(rows, "event.programme.shift." + action, saved, actor).count() == 1
                assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
                    operation_uuid=body["operation_id"]).count() == 1
            if "check-" in operation:
                attendance.refresh_from_db()
                assert attendance.state == ("checked_in" if operation.endswith("in") else "checked_out")
                assert attendance.actor_id == actor.pk
                if operation.endswith("out"):
                    hours = model("EventContributionHours").objects.get(signup=saved)
                    assert (hours.minutes, hours.state) == (20, "pending")
                else:
                    assert not model("EventContributionHours").objects.filter(signup=saved).exists()
        rows["registration"].refresh_from_db()
        assert (rows["registration"].pk, rows["registration"].status) == initial_registration

    def outsider(response, enabled, refusal):
        # 486: public duties are discoverable, signups are personal. 520: a
        # foreign signup/application cannot reveal a feature's enabled state.
        if operation == "list":
            assert response_pair(response) == ((200, None) if enabled else refusal)
            if enabled:
                assert [r["id"] for r in response.data["results"]] == [shift.pk]
        elif operation == "signup-list":
            empty_projection(response, enabled, refusal)
        else:
            assert response_pair(response) == (404, "not_found")

    cycle(space, client, route, kwargs, body, inspect, gates=switches("events.volunteering"), method=method,
        status=201 if operation == "apply" else 200, foreign=member_foreign(native), outsider=outsider)
