"""A2 member help and office-hour routes; personal lists follow decision 486."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a2 import (
    audits, command, cycle, model, participant, staff_world,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
OPERATIONS = ("help-topics", "help-collection:get", "help-collection:post", "help-detail",
              "help-comments:get", "help-comments:post", "help-cancel", "help-reopen",
              "office-hours-list", "office-hours-booking-list", "office-hours-booking-create",
              "office-hours-booking-cancel")


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPERATIONS)
def test_member_help_and_office_hours_keep_owned_rows_across_each_switch(operation, native):
    space, _, _, rows = staff_world(native)
    actor, event = rows["membership"].user, rows["event"]
    client = participant(rows, native)
    # An unrelated active person uses a genuine member device grant, without a
    # staff tenant-selection header; this exercises ownership rather than binding.
    from tests.events.checkin_helpers import make_member
    outsider = make_member(space, username="a2-unrelated-member")
    foreign = member_client(outsider, native)
    application = model("HackathonApplication").objects.get(event=event, member=actor)
    application.state = "confirmed"
    application.registration = rows["registration"]
    application.save(update_fields=["state", "registration"])
    rows["team"].state = "locked"
    rows["team"].save(update_fields=["state"])
    help_ = rows["help"]
    help_.expires_at = timezone.now() + timedelta(hours=1)
    help_.save(update_fields=["expires_at"])
    slot = rows["shift"]
    slot.kind, slot.mentor_assignment = "office_hours", rows["role"]
    slot.save(update_fields=["kind", "mentor_assignment"])
    rows["role"].availability = [{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]
    rows["role"].save(update_fields=["availability"])
    if operation == "office-hours-booking-create":  # the mentor's own profile hours come before the role's
        rows["profile"].availability = rows["role"].availability
        rows["profile"].save(update_fields=["availability"])
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    name, _, verb = operation.partition(":")
    method = verb or ("post" if name.endswith(("cancel", "reopen", "create")) else "get")
    body, action, expected, target = {}, None, 200, help_
    if name.startswith("help-") and name not in ("help-topics", "help-collection"):
        kwargs["help_id"] = help_.pk
    if operation == "help-collection:post":
        help_.state = "cancelled"
        help_.save(update_fields=["state"])
        body = command(0, team_id=rows["team"].pk, type_key=rows["help_type"].key, summary="A2 real question")
        action, expected = "help.raise_team", 201
    elif operation == "help-comments:post":
        body, action, expected = command(body="A2 private answer"), "help.comment", 201
    elif name == "help-cancel":
        body, action = command(reason_code="solved_by_team"), "help.cancel"
    elif name == "help-reopen":
        help_.state = "resolved"
        help_.save(update_fields=["state"])
        body, action = command(reason="A2 need another visit"), "help.reopen"
    elif name == "help-comments":
        target = model("EventHelpComment").objects.create(event=event, makerspace=space,
            request=help_, author=actor, origin="team", body="A2 retained comment")
    elif name.startswith("office-hours-booking"):
        if name.endswith("create"):
            kwargs["slot_id"] = slot.pk
            body, action, expected = command(slot.version, team_id=rows["team"].pk), "office_hours.book", 201
        else:
            target = model("OfficeHoursBooking").objects.create(event=event, makerspace=space,
                slot=slot, team=rows["team"], booked_by=actor, mentor_assignment=rows["role"],
                operation_uuid=uuid4())
            if name.endswith("cancel"):
                kwargs["booking_id"] = target.pk
                body, action = command(target.version), "office_hours.cancel"

    def inspect(response):
        data = response.data
        if action:
            assert audits(space, actor, "event.programme." + action).count() == 1
            receipt = model("EventCommandReceipt").objects.get(event=event, actor=actor,
                operation_uuid=body["operation_id"])
            assert receipt.response_reference["id"] == data["id"]
            if name == "help-collection":
                saved = model("EventHelpRequest").objects.get(pk=data["id"])
                assert (saved.team_id, saved.summary, saved.state) == (rows["team"].pk, "A2 real question", "open")
                assert list(model("MentorNotificationIntent").objects.filter(request=saved).values_list(
                    "kind", "generation")) == [("created", 1)]
            elif name == "help-comments":
                assert list(help_.comments.values_list("author_id", "body", "origin")) == [
                    (actor.pk, "A2 private answer", "team")]
            elif name.startswith("help-"):
                help_.refresh_from_db()
                assert (help_.version, help_.state) == (2, "cancelled" if name.endswith("cancel") else "open")
                assert list(help_.actions.values_list("actor_id", "kind", "note")) == [
                    (actor.pk, "cancel" if name.endswith("cancel") else "reopen", body.get("reason", ""))]
            else:
                saved = model("OfficeHoursBooking").objects.get(pk=data["id"])
                assert (saved.slot_id, saved.team_id, saved.booked_by_id, saved.state) == (
                    slot.pk, rows["team"].pk, actor.pk, "cancelled" if name.endswith("cancel") else "booked")
                assert model("OfficeHoursBooking").objects.filter(event=event, booked_by=actor).count() == 1
                if name.endswith("cancel"):
                    assert list(audits(space, actor, "event.office_hours.cancelled").values_list("target_id", "meta")) == [
                        (str(saved.pk), {"event_id": event.pk, "reason_code": "team_cancelled"})]
        elif "results" in data:
            expected_id = rows["help_type"].key if name == "help-topics" else (
                slot.pk if name == "office-hours-list" else target.pk)
            assert data["count"] == 1
            assert [row["key" if name == "help-topics" else "id"] for row in data["results"]] == [expected_id]
        else:
            assert (data["id"], data["summary"]) == (help_.pk, help_.summary)

    personal_list = operation in ("help-collection:get", "office-hours-booking-list")
    def check_outsider(response, enabled, refusal):
        if personal_list:
            assert response_pair(response) == ((200, None) if enabled else refusal)
            if enabled:
                assert (response.data["count"], response.data["results"]) == (0, [])
        elif operation == "office-hours-list":
            # #128 C-36: a nonparticipant in a team hackathon must use a team.
            # This discovery collection exposes public-space policy (486), not
            # another participant's booking or help-request row.
            from apps.makerspaces.platform import feature_enabled
            if enabled or refusal in ((403, "membership_required"), (404, "not_found")):
                expected = ((400, "team_required") if feature_enabled(space, "events.hackathons")
                    else (403, "registration_required"))
            else:
                expected = refusal
            assert response_pair(response) == expected
        else:
            # 520: a person without object/participant standing must not learn
            # the switch state. Keep this strict even if a view gates too early.
            assert response_pair(response) == (404, "not_found")

    switches = [("events", (404, "module_disabled")), ("events.mentoring", (404, "feature_disabled"))]
    if not personal_list:
        switches.extend((key, (403, "membership_required")) for key in ("membership", "member_accounts"))
    team_eligibility = not personal_list and name != "help-topics"
    if team_eligibility:
        switches.extend((key, (404, "not_found")) for key in ("events.hackathons", "events.applications"))
    cycle(space, client, foreign, "member-" + name, kwargs, body, inspect,
          method=method, status=expected, outsider_inspect=check_outsider,
          switches=switches, alternatives=("events.hackathons", "events.applications") if team_eligibility else ())
