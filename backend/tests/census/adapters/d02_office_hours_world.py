"""A real office-hour slot and, for cancellation, a real booking made by the booking writer.

The slot is created by the management shift writer (posting -> shift), never by a row insert,
so its capacity, deadline, mentor-assignment and event-window guards all ran. The booking uses the
team-asker path of ``office_hours_workflow.book`` (the actor leads an eligible team), so the
cancel contract starts from the one state the product itself can reach.
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d02_workflow_worlds import envelope


def office_hours(operation, world, *, role, team):
    owner, name = operation.view_key, operation.name.rsplit(":", 1)[-1]
    if ".views_office_hours." not in owner or "OfficeHoursBooking" not in owner:
        return
    from apps.events.contributions import management_workflow as management
    from apps.events.mentoring.office_hours_workflow import book

    event, actor = world.objects["event"], world.actor
    posting = management.save_posting(actor=actor, event_id=event.pk, payload=envelope(
        role="volunteer", title="D02 office hours", state="open", opens_at=timezone.now() - timedelta(hours=1),
        closes_at=event.ends_at)).row
    now = timezone.now()
    starts = max(now + timedelta(minutes=30), event.starts_at)  # inside the event even when it has not started yet (D07 world)
    ends = min(event.ends_at, starts + timedelta(minutes=60))
    # A slot must start in the future and end inside the event; a shorter window is a named gap.
    assert starts < ends <= event.ends_at, "D02 office-hour slot needs an active event window"
    slot = management.save_shift(actor=actor, event_id=event.pk, payload=envelope(
        posting_id=posting.pk, kind="office_hours", mentor_assignment_id=role.pk, task="D02 office hours",
        starts_at=starts, ends_at=ends, signup_deadline=now + timedelta(minutes=15), capacity=2,
        state="open")).row
    world.objects.update(slot=slot, shift=slot, posting=posting)
    if "BookingCancel" not in owner:
        return
    payload = envelope(slot.version, team_id=team.pk)
    from uuid import UUID
    payload["operation_id"] = UUID(payload["operation_id"])
    booking = book(actor=actor, event_id=event.pk, slot_id=slot.pk, payload=payload).row
    world.objects["booking"] = booking
