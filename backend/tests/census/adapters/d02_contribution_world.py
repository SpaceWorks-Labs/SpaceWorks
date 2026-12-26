"""Admitted role/shift states, including a different person for hours verification."""
from datetime import timedelta
from uuid import UUID, uuid4

from django.utils import timezone

from tests.census.adapters.d02_workflow_worlds import envelope


def role_payload(event, version=0):
    from apps.events.hackathons.admission_models import HackathonConfig
    config = HackathonConfig.objects.filter(event=event).first()
    coc = {"revision": config.coc_revision, "accepted": True} if config else {}
    payload = envelope(version, form={}, answers={}, coc=coc, event_date_revision=event.event_date_revision)
    # The route serializer's UUIDField hands the services a UUID; these are direct service calls.
    payload["operation_id"] = UUID(payload["operation_id"])
    return payload


def contributions(operation, world):
    from apps.events.contributions import management_workflow as management, role_workflow as roles
    from apps.events.contributions import shift_workflow as shifts, attendance_workflow as attendance
    from tests.events.checkin_helpers import make_member

    event, actor = world.objects["event"], world.actor
    cls = getattr(operation.callback, "cls", None)
    action = getattr(cls, "action", "")
    name = operation.name.rsplit(":", 1)[-1]
    if name == "events-programme-admin-sponsors-list":
        return
    if name == "events-programme-admin-sponsors-detail":
        from apps.events.contributions.sponsor_workflow import save_sponsor, sponsors_for

        result = save_sponsor(event=event, actor=actor, payload={
            "operation_id": uuid4(), "expected_version": 0, "label": "D02 original sponsor",
        })
        world.objects["sponsor"] = sponsors_for(event).get(pk=result["id"])
        return
    if name.endswith("role-application-decline"):
        action = "decline"
    # A member or borrower actor has no standing here (593/1204: its refusal is the 404 a missing event gets), so a
    # posting for a member-facing route is opened by a staff person of the space, never by the route's own actor.
    from apps.accounts.tenant_refusal import has_staff_standing
    author = actor
    if not has_staff_standing(actor, world.space.pk):
        from tests.accounts.account_factories import make_staff
        author = world.objects.get("posting_staff") or make_staff(
            world.space, username="d02-posting-staff", role_slug="space_manager")
        world.objects["posting_staff"] = author
    posting = management.save_posting(actor=author, event_id=event.pk, payload=envelope(
        role="volunteer", title="D02 bench crew", state="open", opens_at=timezone.now() - timedelta(hours=1),
        closes_at=event.ends_at)).row
    world.objects["posting"] = posting
    if name.endswith("role-application-create") or name.endswith("roles-list"):
        return
    # A second real account must own the hours or requirement evidence the staff
    # actor verifies. The self-verification guards stay enabled in every service.
    verification = any(word in name for word in ("verify-hours", "adjust-hours", "requirement-completions"))
    owner = make_member(world.space, "d02-contributor") if verification else actor
    role = roles.apply(actor=owner, event_id=event.pk, posting_id=posting.pk, payload=role_payload(event)).row
    world.objects.update(role=role, assignment=role)
    if action in {"approve", "reject", "decline"}:
        roles.edit(actor=owner, event_id=event.pk, assignment_id=role.pk,
                   payload=role_payload(event, role.version), submit=True)
        role.refresh_from_db()
    shift_action = "shift" in name
    if action in {"complete", "revoke", "reopen_answers"} or shift_action:
        if role.state == "draft":
            roles.edit(actor=owner, event_id=event.pk, assignment_id=role.pk,
                       payload=role_payload(event, role.version), submit=True)
            role.refresh_from_db()
        roles.transition(actor=actor, event_id=event.pk, assignment_id=role.pk,
                         payload=envelope(role.version), action="approve")
        role.refresh_from_db()
    if not shift_action:
        return
    # The future shift permits signup/approval and its explicit 60-minute grace
    # admits present-time check-in. No mocked clock or status update is needed.
    # 1290 sweep: keep signup open when the event is already running; backend/apps/events/contributions/shift_workflow.py:84 and attendance_workflow.py:41-44
    starts_at = max(event.starts_at, timezone.now() + timedelta(minutes=10))
    shift = management.save_shift(actor=actor, event_id=event.pk, payload=envelope(
        posting_id=posting.pk, task="D02 duty", starts_at=starts_at, ends_at=event.ends_at,
        signup_deadline=starts_at - timedelta(minutes=1), state="open", approval_required=True,
        grace_minutes=60)).row
    world.objects["shift"] = shift
    if name.endswith("shift-apply") or name.endswith("shifts-list"):
        return
    signup = shifts.apply(actor=owner, event_id=event.pk, shift_id=shift.pk,
                          payload=envelope(shift.version, role_assignment_id=role.pk)).row
    world.objects["signup"] = signup
    if name.endswith("signup-approve"):
        return
    shifts.transition(actor=actor, event_id=event.pk, signup_id=signup.pk,
                      payload=envelope(signup.version), action="approve", staff=True)
    signup.refresh_from_db()
    if name.endswith("no-show"):
        # A no-show is recorded only after the shift has ended; signup needed it open first.
        now = timezone.now()
        type(shift).objects.filter(pk=shift.pk).update(starts_at=now - timedelta(minutes=90),
            ends_at=now - timedelta(minutes=30), signup_deadline=now - timedelta(minutes=91))
    if action in {"check_out", "verify_hours", "adjust_hours"} or verification:
        attendance.command(actor=actor, event_id=event.pk, signup_id=signup.pk,
                           payload=envelope(signup.version), action="check_in", staff=True)
        signup.refresh_from_db()
    if verification:
        attendance.command(actor=actor, event_id=event.pk, signup_id=signup.pk,
                           payload=envelope(signup.version), action="check_out", staff=True)
        signup.refresh_from_db()
    if "adjust-hours" in name:
        attendance.command(actor=actor, event_id=event.pk, signup_id=signup.pk,
                           payload=envelope(signup.version), action="verify_hours", staff=True)
        signup.refresh_from_db()
