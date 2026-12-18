"""Local contributor decisions, requirements, admission, and duty shifts."""
from datetime import timedelta

from tests.census.adapters.d02_contribution_world import role_payload
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import member, new_event


ROLE_STATES = {"approve": "approved", "reject": "declined", "complete": "completed",
               "revoke": "revoked", "reconfirm": "draft", "reopen-answers": "draft"}
REQUIREMENTS = {"requirement-completions", "requirement-overrides"}
ROLES = {("roles-" + action, "POST") for action in ROLE_STATES.keys() | REQUIREMENTS | {"admit", "list"}}
SHIFTS = {("shifts-list", "POST"), ("shift-signup-check-in", "POST"), ("shift-signup-withdraw", "POST")}
CASES = ROLES | SHIFTS


def posting_for(world, event, *, requirements=None):
    from django.utils import timezone
    from apps.events.contributions.management_workflow import save_posting

    return save_posting(actor=world.actor, event_id=event.pk, payload=envelope(
        role="volunteer", title="D07 workbench crew", state="open",
        opens_at=timezone.now() - timedelta(hours=1), closes_at=event.ends_at,
        requirements=requirements or {})).row


def assignment_for(world, event, posting, person, *, submit, approve):
    from apps.events.contributions import role_workflow

    row = role_workflow.apply(actor=person, event_id=event.pk, posting_id=posting.pk,
                              payload=role_payload(event)).row
    if submit:
        row = role_workflow.edit(actor=person, event_id=event.pk, assignment_id=row.pk,
                                 payload=role_payload(event, row.version), submit=True).row
        assert row.state == "applied"
    if approve:
        row = role_workflow.transition(actor=world.actor, event_id=event.pk, assignment_id=row.pk,
                                       payload=envelope(row.version), action="approve").row
        assert row.state == "approved"
    return row


def role_control(case, world):
    # 1290 sweep: provide each decision's current role version and its applied, approved or imported state; backend/apps/events/contributions/role_workflow.py:126-167
    action = case[0].removeprefix("roles-")
    event = new_event(world, publish=True)
    person = member(world, "contributor")
    bindings = {"pk": event.pk}
    posting = posting_for(world, event, requirements={"training_ids": [73]} if action in REQUIREMENTS else None)
    if action == "list":
        return bindings, envelope(member_id=person.pk, role="volunteer", posting_id=posting.pk), None, posting
    assignment = assignment_for(world, event, posting, person, submit=action not in REQUIREMENTS,
                                approve=action in {"complete", "revoke", "reconfirm", "reopen-answers", "admit"})
    if action == "reconfirm":
        assignment.imported_inert = True
        assignment.save(update_fields=["imported_inert"])

    values = {}
    if action in {"complete", "reject", "reconfirm", "reopen-answers", "requirement-overrides"}:
        values["reason"] = "D07 reviewed contributor decision"
    if action in REQUIREMENTS:
        # 1290 sweep: use the posting's requirement and a separate subject and verifier; backend/apps/events/contributions/requirements_workflow.py:22-76
        values.update(kind="training", reference_id=posting.requirements["training_ids"][0])
    if action == "admit":
        # 1290 sweep: admit a separately approved contributor against an active contributor ticket; backend/apps/events/contributions/admission_adapter.py:79-114
        from apps.events.models import EventTicketType

        ticket = EventTicketType.objects.create(event=event, makerspace=world.space, name="D07 contributor seat",
                                                purpose="contributor", amount=0, capacity=2)
        values.update(ticket_type_id=ticket.pk, capacity_policy="event_capacity")
    return {**bindings, "assignment_id": assignment.pk}, envelope(assignment.version, **values), None, assignment


def shift_control(case, world):
    # 1290 sweep: open a real shift with signup still available and check-in inside its grace period; backend/apps/events/contributions/shift_workflow.py:79-95,136-156 and attendance_workflow.py:31-52
    from django.utils import timezone
    from apps.events.contributions import management_workflow, shift_workflow

    event = new_event(world, publish=True, running=True)
    posting = posting_for(world, event)
    starts_at = timezone.now() + timedelta(minutes=10)
    timing = {"starts_at": starts_at, "ends_at": event.ends_at, "signup_deadline": starts_at - timedelta(minutes=1)}
    payload = envelope(posting_id=posting.pk, task="D07 shift", state="open", approval_required=True, grace_minutes=60)
    bindings = {"pk": event.pk}
    if case == ("shifts-list", "POST"):
        return bindings, {**payload, **{key: value.isoformat() for key, value in timing.items()}}, None, posting
    shift = management_workflow.save_shift(actor=world.actor, event_id=event.pk, payload={**payload, **timing}).row
    person = member(world, "shift")
    assignment = assignment_for(world, event, posting, person, submit=True, approve=True)
    signup = shift_workflow.apply(actor=person, event_id=event.pk, shift_id=shift.pk,
                                  payload=envelope(shift.version, role_assignment_id=assignment.pk)).row
    signup = shift_workflow.transition(actor=world.actor, event_id=event.pk, signup_id=signup.pk,
                                       payload=envelope(signup.version), action="approve", staff=True).row
    assert signup.state == "approved"
    return {**bindings, "signup_id": signup.pk}, envelope(signup.version), None, signup


def control(case, world):
    return role_control(case, world) if case in ROLES else shift_control(case, world)


def assert_control(case, data, witness):
    # 1290 sweep: require the exact contributor, posting or shift and the resulting lifecycle state; backend/apps/events/contributions/views_admin.py:27-31,124-180 and views_completion.py:25-116
    action = case[0].removeprefix("roles-")
    assert data["event_id"] == witness.event_id and data["id"] > 0
    if case == ("roles-list", "POST"):
        assert (data["posting_id"], data["role"], data["state"], data["version"]) == (
            witness.pk, "volunteer", "proposed", 1)
        return
    if action in ROLE_STATES:
        assert (data["id"], data["state"], data["role"]) == (witness.pk, ROLE_STATES[action], witness.role)
        assert data["version"] == witness.version + (2 if action in {"complete", "reject"} else 1)
        if action == "reconfirm":
            assert data["imported_inert"] is False
    elif action == "admit":
        assert (data["assignment_id"], data["state"], data["capacity_policy"]) == (
            witness.pk, "admitted", "event_capacity")
        assert data["registration_id"] > 0
    elif action in REQUIREMENTS:
        assert (data["state"], data["version"]) == ("recorded", 1)
    elif case == ("shifts-list", "POST"):
        assert (data["posting_id"], data["task"], data["state"], data["version"]) == (
            witness.pk, "D07 shift", "open", 1)
    else:
        assert (data["id"], data["shift_id"], data["assignment_id"], data["version"]) == (
            witness.pk, witness.shift_id, witness.assignment_id, witness.version + 1)
        if case[0].endswith("check-in"):
            assert (data["state"], data["attendance"]) == ("approved", "checked_in")
        else:
            assert data["state"] == "withdrawn"
