"""EVT-GAP-C: posting, shift and contributor-role commands on a CLOSED event (cancelled or completed).

Live proofs: `test_contribution_staff_routes_cx11a_a3.py`. The contributor workflows do not read `Event.status`
(the role and shift rows hold the state), so the same valid bodies keep their exact effect, audit row and receipt
after the event is cancelled or completed, except `roles-admit`, which refuses 409 `invalid_transition` ("This event no longer admits contributors") (decision 1172).
"""
import pytest
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import audit, command, model, prepare_admission, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


def close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("operation", ["posting-create", "posting-edit", "shift-create", "shift-edit"])
def test_posting_and_shift_writes_keep_exact_effect_on_a_closed_event(operation, status):
    space, client, _foreign, rows = staff_world(False)
    event, posting, shift = rows["event"], rows["posting"], rows["shift"]
    kwargs, method = {"pk": event.pk}, "post" if operation.endswith("create") else "patch"
    if operation.startswith("posting"):
        route = "admin-volunteer-postings-" + ("list" if method == "post" else "detail")
        body = command(0, role="volunteer", title="EVTGC real posting", state="open",
                       opens_at=timezone.now().isoformat(), closes_at=event.ends_at.isoformat()) if method == "post" \
            else command(title="EVTGC edited posting")
        if method == "patch":
            kwargs["posting_id"] = posting.pk
    else:
        route = "admin-shifts-" + ("list" if method == "post" else "detail")
        body = command(0, posting_id=posting.pk, starts_at=event.starts_at.isoformat(), ends_at=event.ends_at.isoformat(),
                       signup_deadline=event.starts_at.isoformat(), task="EVTGC real shift", capacity=3) \
            if method == "post" else command(task="EVTGC edited shift")
        if method == "patch":
            kwargs["shift_id"] = shift.pk
    close(event, status)
    response = send(client, route, kwargs, body, method)
    assert response_pair(response) == (201 if method == "post" else 200, None), response.data
    posting_row = operation.startswith("posting")
    saved = model("EventRolePosting" if posting_row else "EventShift").objects.get(pk=response.data["id"], event=event)
    field = "title" if posting_row else "task"
    expected = {"posting-create": "EVTGC real posting", "posting-edit": "EVTGC edited posting",
                "shift-create": "EVTGC real shift", "shift-edit": "EVTGC edited shift"}[operation]
    assert (saved.version, getattr(saved, field)) == (1 if method == "post" else 2, expected)
    assert audit(rows, "event.programme." + ("posting.save" if posting_row else "shift.save"), saved).count() == 1
    assert model("EventCommandReceipt").objects.filter(event=event, operation_uuid=body["operation_id"]).count() == 1


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("operation", ["approve", "revoke", "complete", "reconfirm", "reject", "reopen-answers",
                                      "requirement-completions", "requirement-overrides", "admit"])
def test_contributor_role_decisions_keep_exact_effect_on_a_closed_event(operation, status):
    space, client, _foreign, rows = staff_world(False)
    prepare_admission(rows)
    event, posting, role = rows["event"], rows["posting"], rows["volunteer"]
    actor = rows["role"].member
    role.consent_revision = 1
    role.state = "approved" if operation in ("complete", "revoke", "reconfirm", "admit", "reopen-answers") else "applied"
    role.imported_inert = operation == "reconfirm"
    role.save(update_fields=["consent_revision", "state", "imported_inert"])
    kwargs, body, expected = {"pk": event.pk, "assignment_id": role.pk}, command(), 200
    if operation in ("complete", "reconfirm", "reject", "reopen-answers"):
        body["reason"] = "EVTGC reviewed contributor decision"
    elif operation.startswith("requirement"):
        posting.requirements = {"training_ids": [73]}
        posting.save(update_fields=["requirements"])
        body.update(kind="training", reference_id=73)
        if operation == "requirement-overrides":
            body["reason"] = "EVTGC equivalent training checked"
        expected = 201
    elif operation == "admit":
        member = make_member(space, username="evtgc-contributor-admit")
        role = model("EventRoleAssignment").objects.create(event=event, makerspace=space, member=member,
            posting=posting, role="volunteer", state="approved", consent_revision=1)
        kwargs["assignment_id"] = role.pk
        ticket = model("EventTicketType").objects.create(event=event, makerspace=space,
            name="EVTGC contributor seat", purpose="contributor", amount=0, capacity=2)
        body.update(ticket_type_id=ticket.pk, capacity_policy="event_capacity")
        expected = 201
    action = {"reopen-answers": "role.reopen_answers", "requirement-completions": "role.requirement_completed",
              "requirement-overrides": "role.requirement_override", "admit": "contributor.admit"}.get(
                  operation, "role." + operation)
    close(event, status)
    response = send(client, "admin-roles-" + operation, kwargs, body)
    if operation == "admit":
        # The one status-aware decision: a cancelled or completed event no longer admits contributors.
        assert response_pair(response) == (409, "invalid_transition"), response.data
        assert not model("EventContributorAdmission").objects.filter(assignment=role).exists()
        assert audit(rows, "event.programme." + action).count() == 0
        return
    assert response_pair(response) == (expected, None), response.data
    assert audit(rows, "event.programme." + action).count() == 1
    assert model("EventCommandReceipt").objects.filter(
        event=event, actor=actor, operation_uuid=body["operation_id"]).count() == 1
    role.refresh_from_db()
    if not operation.startswith("requirement"):
        state = {"approve": "approved", "revoke": "revoked", "complete": "completed", "reconfirm": "draft",
                 "reject": "declined", "reopen-answers": "draft"}[operation]
        assert (response.data["id"], role.state, response.data["state"]) == (role.pk, state, state)
