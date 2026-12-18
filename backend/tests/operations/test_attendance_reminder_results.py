"""Real SMTP outcomes survive the reminder consumer's fail-safe delivery seam."""

from smtplib import SMTPRecipientsRefused

import pytest

from apps.integrations.models import EmailLog, NotificationPreference
from apps.integrations.models_contract import NotificationEnvelope
from apps.operations.models import ReminderSchedule
from apps.operations.reminder_sweeper import run_reminder_sweep
from tests.operations.test_attendance_reminders import attendance, settled

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("proven_refusal", [True, False], ids=["rejected", "uncertain"])
def test_failed_email_marks_schedule_failed_without_automatic_resend(attendance, monkeypatch, mailoutbox, proven_refusal):
    space, member, row, source, now, domain = attendance

    def fail_send(*args, **kwargs):
        if proven_refusal:
            raise SMTPRecipientsRefused({member.email: (450, "try later")})
        raise OSError("SMTP disconnected")

    monkeypatch.setattr('django.core.mail.EmailMultiAlternatives.send', fail_send)
    counts = run_reminder_sweep(now=now)
    # Domain acceptance is durable; SMTP retry state belongs to the envelope.
    assert counts['dispatched'] == 1 and counts['failed'] == 0
    assert ReminderSchedule.objects.get(makerspace=space).state == ReminderSchedule.State.COMPLETED
    delivery = NotificationEnvelope.objects.get(makerspace=space, event="reminder").deliveries.get(channel="email")
    log = EmailLog.objects.get(makerspace=space, event='reminder')
    # Decision 817: only proven nonacceptance can retry. Uncertainty is held for reconciliation.
    assert delivery.attempt_count == log.attempts == 1
    assert log.status == EmailLog.Status.FAILED
    if proven_refusal:
        assert (delivery.state, delivery.last_error, delivery.retryable) == ("retrying", "provider_error", True)
        assert log.source_metadata["canonical_acceptance"] == "rejected"
        assert delivery.next_attempt_at is not None
    else:
        assert (delivery.state, delivery.last_error, delivery.retryable) == ("held", "unknown_provider_outcome", False)
        assert log.source_metadata["canonical_acceptance"] == "unknown"
        assert delivery.next_attempt_at is None
    repeat = run_reminder_sweep(now=now)
    assert (repeat['dispatched'], repeat['failed']) == (0, 0)
    assert EmailLog.objects.filter(makerspace=space, event='reminder').count() == 1
    assert not mailoutbox


def test_matrix_suppression_counts_as_skipped_and_stays_terminal(attendance, mailoutbox):
    space, member, row, source, now, domain = attendance
    NotificationPreference.objects.filter(makerspace=space, feature=domain, channel='email').update(enabled=False)
    counts = run_reminder_sweep(now=now)
    assert counts['dispatched'] == 1 and counts['failed'] == 0
    envelope = NotificationEnvelope.objects.get(makerspace=space, event="reminder")
    assert not envelope.deliveries.filter(channel="email").exists()
    assert ReminderSchedule.objects.get(makerspace=space).state == ReminderSchedule.State.COMPLETED
    assert run_reminder_sweep(now=now)['dispatched'] == 0
    assert not mailoutbox


def test_personal_email_opt_out_suppresses_attendance_reminder(attendance, mailoutbox):
    from apps.notifications.models import MemberNotificationPreference

    space, member, row, source, now, domain = attendance
    MemberNotificationPreference.objects.create(
        makerspace=space, user=member, feature=domain, channel="email", enabled=False,
    )
    counts = run_reminder_sweep(now=now)
    assert counts["dispatched"] == 1 and counts["failed"] == 0
    envelope = NotificationEnvelope.objects.get(makerspace=space, event="reminder")
    assert envelope.recipient_id == member.pk
    assert not envelope.deliveries.filter(channel="email").exists()
    assert not EmailLog.objects.filter(makerspace=space, event="reminder").exists()
    assert ReminderSchedule.objects.get(makerspace=space).state == ReminderSchedule.State.COMPLETED
    assert not mailoutbox


def test_attendance_reminder_reaches_only_owners_personal_inbox(attendance, mailoutbox):
    from apps.notifications.models import NotificationInboxRow

    space, member, row, source, now, domain = attendance
    space.enabled_features = [*space.enabled_features, "notifications.member_inbox"]
    space.save(update_fields=["enabled_features"])
    NotificationPreference.objects.update_or_create(
        makerspace=space, feature=domain, channel="in_app", defaults={"enabled": True},
    )
    assert run_reminder_sweep(now=now)["dispatched"] == 1
    inbox = NotificationInboxRow.objects.get(makerspace=space)
    assert inbox.user_id == member.pk
    assert inbox.feature == domain and inbox.event == "reminder"
    assert run_reminder_sweep(now=now)["dispatched"] == 0
    assert NotificationInboxRow.objects.filter(makerspace=space).count() == 1
    assert len(mailoutbox) == 1


def test_future_second_step_cannot_starve_later_members_first_step(attendance, mailoutbox):
    from apps.bookings.models import Booking
    from tests.events.checkin_helpers import make_member, register

    space, member, row, source, now, domain = attendance
    field = 'event_reminder_lead_hours' if domain == 'events' else 'booking_reminder_lead_hours'
    setattr(space, field, [24, 2])
    space.save(update_fields=[field])
    another = make_member(space, 'next-reminder-member')
    type(another).objects.filter(pk=another.pk).update(email_verified_at=now)
    if domain == 'events':
        settled(register(row.event, another), now)
    else:
        # BK-D sends booking mail only to the owner's verified account address.
        type(another).objects.filter(pk=another.pk).update(email_verified_at=now)
        Booking.objects.create(space=row.space, member=another, name='Another', email=another.email,
                               phone='123', starts_at=row.starts_at, ends_at=row.ends_at,
                               status=Booking.Status.CONFIRMED)
    assert run_reminder_sweep(now=now, limit=1)['dispatched'] == 1
    assert run_reminder_sweep(now=now, limit=1)['dispatched'] == 1
    assert run_reminder_sweep(now=now, limit=1)['dispatched'] == 0
    assert len(mailoutbox) == 2
    schedules = ReminderSchedule.objects.filter(makerspace=space)
    assert schedules.filter(state='completed', offset_seconds=-86400).count() == 2
    assert schedules.filter(state='pending', offset_seconds=-7200).count() == 2
