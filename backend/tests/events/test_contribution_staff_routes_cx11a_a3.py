"""A3 posting/shift management and contributor lifecycle command effects."""
import pytest
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import (
    audit, command, cycle, missing_event, model, prepare_admission, staff_world, switches,
)

from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("kind", ["volunteer", "mentor"])
@pytest.mark.parametrize("operation", ["posting-create", "posting-edit", "shift-create", "shift-edit"])
def test_contributor_configuration_writes_retained_version_and_audit(operation, kind, native):
    space, client, foreign, rows = staff_world(native)
    event, posting, shift = rows["event"], rows["posting"], rows["shift"]
    if kind == "mentor":
        posting = model("EventRolePosting").objects.create(event=event, makerspace=space, role=kind,
            title="A3 mentor posting", opens_at=timezone.now(), closes_at=event.ends_at)
        shift = model("EventShift").objects.create(event=event, makerspace=space, posting=posting,
            kind="office_hours", mentor_assignment=rows["role"], starts_at=event.starts_at,
            ends_at=event.ends_at, signup_deadline=event.starts_at, task="A3 mentor slot")
    kwargs, method = {"pk": event.pk}, "post" if operation.endswith("create") else "patch"
    if operation.startswith("posting"):
        route = "admin-volunteer-postings-" + ("list" if method == "post" else "detail")
        body = command(0, role=kind, title="A3 real posting", state="open",
            opens_at=timezone.now().isoformat(), closes_at=event.ends_at.isoformat()) if method == "post" else command(title="A3 edited posting")
        if method == "patch":
            kwargs["posting_id"] = posting.pk
    else:
        route = "admin-shifts-" + ("list" if method == "post" else "detail")
        body = command(0, posting_id=posting.pk, starts_at=event.starts_at.isoformat(),
            ends_at=event.ends_at.isoformat(), signup_deadline=event.starts_at.isoformat(),
            task="A3 real shift", capacity=3) if method == "post" else command(task="A3 edited shift")
        if method == "patch":
            kwargs["shift_id"] = shift.pk
        elif kind == "mentor":
            body.update(kind="office_hours", mentor_assignment_id=rows["role"].pk)

    def inspect(response):
        saved = model("EventRolePosting" if operation.startswith("posting") else "EventShift").objects.get(pk=response.data["id"], event=event)
        assert saved.version == (1 if method == "post" else 2)
        field = "title" if operation.startswith("posting") else "task"
        expected = ("A3 real posting" if method == "post" else "A3 edited posting") if field == "title" else (
            "A3 real shift" if method == "post" else "A3 edited shift")
        assert (response.data[field], getattr(saved, field)) == (expected, expected)
        assert audit(rows, "event.programme." + ("posting.save" if field == "title" else "shift.save"), saved).count() == 1
        assert model("EventCommandReceipt").objects.filter(event=event, operation_uuid=body["operation_id"]).count() == 1
        if field == "task":
            assert (saved.posting_id, saved.starts_at, saved.ends_at) == (posting.pk, event.starts_at, event.ends_at)

    cycle(space, client, route, kwargs, body, inspect, gates=switches("events.volunteering" if kind == "volunteer" else "events.mentoring"),
        method=method, status=201 if method == "post" else 200, foreign=foreign, missing=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("kind", ["volunteer", "mentor"])
@pytest.mark.parametrize("operation", ["approve", "revoke", "complete", "reconfirm", "reject", "reopen-answers",
                                      "requirement-completions", "requirement-overrides", "admit"])
def test_contributor_staff_decisions_keep_effect_and_gate_before_replay(operation, kind, native):
    space, client, foreign, rows = staff_world(native)
    prepare_admission(rows)
    event, posting, role = rows["event"], rows["posting"], rows["volunteer"]
    if kind == "mentor":
        posting = model("EventRolePosting").objects.create(event=event, makerspace=space, role=kind,
            title="A3 mentor decision", opens_at=timezone.now(), closes_at=event.ends_at)
        role = model("EventRoleAssignment").objects.create(event=event, makerspace=space, posting=posting,
            member=rows["membership"].user, role=kind, state="applied")
    actor = rows["role"].member
    role.consent_revision = 1
    role.state = "approved" if operation in ("complete", "revoke", "reconfirm", "admit", "reopen-answers") else "applied"
    role.imported_inert = operation == "reconfirm"
    role.save(update_fields=["consent_revision", "state", "imported_inert"])
    kwargs = {"pk": event.pk, "assignment_id": role.pk}
    body, status = command(), 200
    if operation in ("complete", "reconfirm", "reject", "reopen-answers"):
        body["reason"] = "A3 reviewed contributor decision"
    elif operation.startswith("requirement"):
        posting.requirements = {"training_ids": [73]}
        posting.save(update_fields=["requirements"])
        body.update(kind="training", reference_id=73)
        if operation == "requirement-overrides":
            body["reason"] = "A3 equivalent training checked"
        status = 201
    elif operation == "admit":
        # A separate person avoids reusing the borrower's participant registration.
        member = make_member(space, username="a3-contributor-admit")
        role = model("EventRoleAssignment").objects.create(event=event, makerspace=space,
            member=member, posting=posting, role=kind, state="approved", consent_revision=1)
        kwargs["assignment_id"] = role.pk
        ticket = model("EventTicketType").objects.create(event=event, makerspace=space,
            name="A3 contributor seat", purpose="contributor", amount=0, capacity=2)
        body.update(ticket_type_id=ticket.pk, capacity_policy="event_capacity")
        status = 201

    action = {"reopen-answers": "role.reopen_answers", "requirement-completions": "role.requirement_completed",
              "requirement-overrides": "role.requirement_override", "admit": "contributor.admit"}.get(operation, "role." + operation)
    def inspect(response):
        role.refresh_from_db()
        assert audit(rows, "event.programme." + action).count() == 1
        assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
            operation_uuid=body["operation_id"]).count() == 1
        if operation.startswith("requirement"):
            name = "EventContributorRequirementCompletion" if operation.endswith("completions") else "EventRequirementOverride"
            saved = model(name).objects.get(pk=response.data["id"], event=event)
            assert (saved.kind, saved.reference_id, saved.posting_id if operation.endswith("completions") else saved.assignment_id) == (
                "training", 73, posting.pk if operation.endswith("completions") else role.pk)
            assert (saved.verified_by_id if operation.endswith("completions") else saved.actor_id) == actor.pk
        elif operation == "admit":
            saved = model("EventContributorAdmission").objects.get(pk=response.data["id"], assignment=role)
            registration = saved.registration
            assert (registration.member_id, registration.event_id, registration.ticket_type_id, registration.status) == (
                member.pk, event.pk, ticket.pk, "registered")
            assert response.data["registration_id"] == registration.pk
            assert audit(rows, "event.registration_created", registration).count() == 1
        else:
            state = {"approve": "approved", "revoke": "revoked", "complete": "completed", "reconfirm": "draft",
                     "reject": "declined", "reopen-answers": "draft"}[operation]
            assert (response.data["id"], role.state, response.data["state"]) == (role.pk, state, state)
            if operation == "approve":
                assert (role.approved_by_id, role.consent_revision) == (actor.pk, 1)
                assert role.answer_locked_at is not None
            if operation in ("reconfirm", "reopen-answers"):
                assert (role.imported_inert, role.answer_locked_at, role.date_review_required) == (False, None, True)
                assert model("EventRoleAnswerRevision").objects.filter(assignment=role, actor=actor).count() == 1

    gates = switches("events.volunteering" if kind == "volunteer" else "events.mentoring")
    if operation == "admit":
        gates = (*gates, ("events.ticket_types", (404, "feature_disabled")),
                 ("membership", (403, "membership_required")))
    cycle(space, client, "admin-roles-" + operation, kwargs, body, inspect,
        gates=gates, status=status, foreign=foreign, missing=missing_event(kwargs))
