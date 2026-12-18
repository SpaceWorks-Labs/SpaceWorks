"""Real contributor adapters and safe-reference notice fixtures for pass 21."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.contributions import notifications as contribution
from apps.events.contributions import ports as port_registry
from apps.events.contributions.models_notices import EventContributorNotice
from apps.events.contributions.models_shifts import EventShift, EventShiftSignup
from apps.events.contributions.runtime import ContributorPorts
from apps.events.contributions.runtime_notices import register
from apps.events.mentoring import notifications as mentoring
from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType, OfficeHoursBooking
from apps.events.mentoring.models_rounds import MentorNotificationIntent
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.programme.mentoring.helpers import setup_help


def notice_world(settings, monkeypatch):
    # Register restoration before setup_help installs its area-specific test port.
    monkeypatch.setattr(port_registry, "_adapter", port_registry._adapter)
    space, event, users, mentors, roles, team, _ = setup_help(settings)
    # setup_help uses test ports for other domain tests. These tests exercise the
    # installed production source checks, recipients, outbox and deduplication.
    monkeypatch.setattr(port_registry, "_adapter", ContributorPorts())
    register()
    now = timezone.now()
    # The volunteer subject and office-hours subject own different capabilities.
    from apps.events.contributions.models_roles import EventRoleAssignment
    shift = EventShift.objects.get(event=event, kind="volunteer")
    role = EventRoleAssignment.objects.get(event=event, member=users[0], role="volunteer")
    signup = EventShiftSignup.objects.create(event=event, makerspace=space, shift=shift,
        assignment=role, member=users[0], state="approved")
    slot = EventShift.objects.create(event=event, makerspace=space, posting=shift.posting,
        mentor_assignment=roles[0], kind="office_hours", starts_at=shift.starts_at,
        ends_at=shift.ends_at, signup_deadline=shift.signup_deadline, task="Office hours")
    booking = OfficeHoursBooking.objects.create(event=event, makerspace=space, slot=slot,
        team=team, booked_by=users[0], mentor_assignment=roles[0], state="cancelled", operation_uuid=uuid4())
    request = EventHelpRequest.objects.create(event=event, makerspace=space,
        type=EventHelpType.objects.get(event=event), raised_by=users[0], origin="attendee",
        summary="Safe notice test", exclusive_until=now, state="cancelled")
    volunteer = EventContributorNotice.objects.create(event=event, makerspace=space, signup=signup,
        kind="week", generation=shift.version, available_at=now - timedelta(minutes=3))
    booked = EventContributorNotice.objects.create(event=event, makerspace=space, booking=booking,
        kind="booking_cancelled", generation=booking.version, available_at=now - timedelta(minutes=2))
    help_ = MentorNotificationIntent.objects.create(event=event, makerspace=space, request=request,
        kind="cancelled", generation=1, available_at=now - timedelta(minutes=1))
    return SimpleNamespace(space=space, event=event, users=users, mentors=mentors, signup=signup,
        roles=roles, request=request, rows={"signup": volunteer, "booking": booked, "help": help_})


def subject(world, kind):
    row = world.rows[kind]
    worker = mentoring if kind == "help" else contribution
    feature = "events.volunteering" if kind == "signup" else "events.mentoring"
    recipients = [world.users[0].pk] if kind == "signup" else (
        [world.users[0].pk, world.mentors[0].pk] if kind == "booking" else [user.pk for user in world.mentors])
    return row, worker, feature, sorted(recipients)


def envelopes(row):
    from apps.events.contributions.runtime_notices import HELP_SOURCE, CONTRIBUTION_SOURCE
    source = HELP_SOURCE if isinstance(row, MentorNotificationIntent) else CONTRIBUTION_SOURCE
    return NotificationEnvelope.objects.filter(source_kind=source, source_id=str(row.pk))


def assert_delivered(world, kind, attempts):
    from tests.events.test_preparation_refusals_r16_cx11a import retained
    from tests.modules.test_switch_matrix_objects_ev_support import no_writes
    row, worker, _, recipient_ids = subject(world, kind)
    row.refresh_from_db()
    assert row.delivered_at is not None
    assert (row.claim_uuid, row.claim_until, row.attempts) == (None, None, attempts)
    prefix = "event.mentor_notice" if kind == "help" else "event.contributor_notice"
    audits = AuditLog.objects.filter(makerspace=world.space, target_type=row._meta.label_lower,
        target_id=str(row.pk), action__startswith=prefix)
    assert list(audits.order_by("pk").values_list("action", flat=True)) == [
        prefix + ".claimed"] * attempts + [prefix + ".delivered"]
    key = "event-help" if kind == "help" else "event-contribution"
    assert list(envelopes(row).order_by("recipient_id").values_list("recipient_id", "dedup_key")) == [
        (pk, f"{key}:{row.pk}:{row.generation}:{pk}") for pk in recipient_ids]
    before = retained(world.space)
    with no_writes():
        assert worker.deliver_one(row.pk) is False
    assert retained(world.space) == before
