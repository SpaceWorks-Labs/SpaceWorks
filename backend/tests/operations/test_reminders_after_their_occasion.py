"""A source switched on again after weeks must send nothing outdated (decision 2464, item 4).

Every registered source is listed here with what ends it, so a new source cannot be added without saying.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models import EmailLog
from apps.integrations.reminders_deferred import STALE_AFTER, dispatch
from apps.operations.reminder_registry import registered_sources
from apps.operations.reminder_types import ReminderMessage
from tests.audit_mac_helpers import make_space

# Says something about a moment: refused once that moment is over.
PAST_ITS_MOMENT = {
    "events.registration": "the event has started",
    "bookings.booking": "the booked time has started",
    "events.volunteer_shift": "the shift has started",
    "events.office_hours": "the booked time has ended",
    "events.mentor_help": "the help request closed or the event ended",
    "stage_forms": "the form's due time has passed",
    "events.rsvp_deadline": "the answer deadline has passed",
    "event_reimbursements.award_accept": "the accept-by time has passed",
    "event_reimbursements.claim_due": "the claim deadline has passed",
    "machines.certification_expiry": "the expiry is more than a week old",
    "machines.certification_digest": "the digest's day is over",
    "membership.renewal": "the step is more than its timely window old",
    "membership.grace_ending": "the grace window is over",
    "maintenance.incident_actions": "the due day has passed",
    "notifications.deferred": "the held message is more than a week past its release",
}
# Says something that is still true when it goes out late: refused as soon as it stops being true.
STILL_TRUE = {
    "membership.admission_payment": "the application still awaits payment and has not expired",
    "payments.due": "the charge is still owed",
    "loans.return": "the loan is still out",
    "loans.escalation": "the loan is still out",
    "membership.payment_pending": "the payment is still pending",
    "membership.application_waiting": "the application is still waiting",
    "inventory.back_available": "the item is still available",
    "stocktake.scheduled": "the count is still due",
    "maintenance.meter": "the machine is still due by its meter",
    "maintenance.due": "overdue work is still open; 'due soon' is refused after the day",
    "maintenance.items": "overdue work is still open; 'due soon' is refused after the day",
    "maintenance.rooms": "overdue work is still open; 'due soon' is refused after the day",
    "finance.event_payout_details": "the payout details are still missing",
}


def test_every_source_says_what_makes_its_message_outdated():
    known = set(PAST_ITS_MOMENT) | set(STILL_TRUE)
    unlisted = {source.key for source in registered_sources()} - known
    assert not unlisted, f"Say when these stop being worth sending: {sorted(unlisted)}"
    assert not set(PAST_ITS_MOMENT) & set(STILL_TRUE)


@pytest.mark.django_db
def test_a_message_held_for_weeks_is_dropped_not_sent():
    space = make_space("held-too-long")
    now = timezone.now()
    released = now - STALE_AFTER - timedelta(minutes=1)
    log = EmailLog.objects.create(
        makerspace=space, to_email="someone@example.test", subject="Old news", text_body="Old",
        status="pending", error="deferred:email:then")

    class Row:
        kind, due_at, subject = "deferred", released, f"email:{log.pk}:then"

    dispatch(space, Row, ReminderMessage(title="t", event="e"), now, None)
    log.refresh_from_db()
    assert (log.status, log.error) == ("skipped", "expired_before_release")
