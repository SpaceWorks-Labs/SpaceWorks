"""Claim and handover are one transaction: crash, retry, lease, two workers, one mail per item (2398)."""
from dataclasses import replace
from datetime import timedelta
from threading import Event, Thread

import pytest
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.reminder_nudges import discover_payments
from apps.notifications.models import Notification
from apps.operations import reminder_handover, reminder_registry, reminder_services, reminder_sweeper
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_services import claim_reminders, schedule_reminders
from apps.payments.models import Payment
from tests.messaging.test_reminder_nudges import lifecycle
from tests.operations.reminder_example import EXAMPLE_SOURCE
from tests.operations.test_reminder_sweeper import _booking
from tests.return_helpers import make_space
from tests.test_notification_families_f3 import family_world

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def example_source(monkeypatch):
    monkeypatch.setattr(reminder_registry, "REMINDER_SOURCES", (EXAMPLE_SOURCE,))


def _due(slug):
    now = timezone.now()
    space = make_space(slug)
    booking = _booking(space, now)
    row, = schedule_reminders(makerspace=space, source=EXAMPLE_SOURCE.key,
                              subject=str(booking.pk), kind="starts", due_at=now)
    return space, row, now


def _notices(space):
    return Notification.objects.filter(makerspace=space, event="example.booking.starts").count()


class _Crash(BaseException):
    """A worker that dies: nothing may catch it."""


def test_a_crash_after_the_handover_leaves_neither_claim_nor_notice(monkeypatch):
    space, row, now = _due("handover-crash")
    send = reminder_handover.emit_notification

    def die(*args, **kwargs):
        send(*args, **kwargs)
        raise _Crash

    monkeypatch.setattr(reminder_handover, "emit_notification", die)
    with pytest.raises(_Crash):
        reminder_sweeper.run_reminder_sweep(now=now)
    row.refresh_from_db()
    assert (row.state, row.claim_token, _notices(space)) == ("pending", None, 0)
    monkeypatch.setattr(reminder_handover, "emit_notification", send)
    assert reminder_sweeper.run_reminder_sweep(now=now)["dispatched"] == 1
    assert reminder_sweeper.run_reminder_sweep(now=now)["dispatched"] == 0
    assert _notices(space) == 1


def test_a_failed_handover_is_sent_on_the_retry(monkeypatch):
    space, row, now = _due("handover-retry")
    send = reminder_handover.emit_notification

    def fail(*args, **kwargs):
        raise RuntimeError("emitter unavailable")

    monkeypatch.setattr(reminder_handover, "emit_notification", fail)
    assert reminder_sweeper.run_reminder_sweep(now=now)["failed"] == 1
    monkeypatch.setattr(reminder_handover, "emit_notification", send)
    # The space was paused for a week before the retry: the step is still due and goes out once.
    assert reminder_sweeper.run_reminder_sweep(now=now + timedelta(days=7))["dispatched"] == 1
    assert reminder_sweeper.run_reminder_sweep(now=now + timedelta(days=8))["dispatched"] == 0
    row.refresh_from_db()
    assert (row.state, _notices(space)) == ("completed", 1)
    assert AuditLog.objects.get(makerspace=space, action="operations.failure_recovered").meta["closed_reason"] == "sent"


def test_two_workers_hand_one_step_over_once(monkeypatch):
    space, row, now = _due("handover-two")
    send, inside, go = reminder_handover.emit_notification, Event(), Event()

    def held(*args, **kwargs):
        inside.set()
        assert go.wait(10)
        send(*args, **kwargs)

    monkeypatch.setattr(reminder_handover, "emit_notification", held)
    counts = []

    def sweep():
        try:
            counts.append(reminder_sweeper.run_reminder_sweep(now=now))
        finally:
            connection.close()

    first, second = Thread(target=sweep), Thread(target=sweep)
    first.start()
    assert inside.wait(10)
    second.start()
    second.join(2)  # it skips the held row, or waits for the tenant and then finds it done
    go.set()
    first.join(10)
    second.join(10)
    assert sorted(result["dispatched"] for result in counts) == [0, 1]
    assert _notices(space) == 1


def test_a_lease_is_taken_over_only_after_it_ends(monkeypatch):
    monkeypatch.setattr(reminder_registry, "REMINDER_SOURCES",
                        (replace(EXAMPLE_SOURCE, hands_over_in_claim=False),))
    space, row, now = _due("handover-lease")
    assert claim_reminders(makerspace=space, source=EXAMPLE_SOURCE.key, now=now)  # and the worker is gone
    rows = ReminderSchedule.objects.filter(pk=row.pk)
    rows.update(claimed_at=now - reminder_handover.LEASE + timedelta(minutes=1))
    assert reminder_sweeper.run_reminder_sweep(now=now)["dispatched"] == 0
    rows.update(claimed_at=now - reminder_handover.LEASE)
    assert reminder_sweeper.run_reminder_sweep(now=now)["dispatched"] == 1
    assert _notices(space) == 1


def test_a_due_payment_mail_wins_over_the_pending_payment_nudge():
    space, _, _, payment = family_world("handover-one-mail")
    lifecycle(space)
    now = timezone.now()
    Payment.objects.filter(pk=payment.pk).update(created_at=now - timedelta(hours=49))
    assert [s.subject for s in discover_payments(space, now, 50, None)] == [str(payment.pk)]
    row, = schedule_reminders(makerspace=space, source="payments.due", subject=str(payment.pk),
                              kind="day:3", due_at=now)
    claim, = claim_reminders(makerspace=space, source="payments.due", now=now)
    reminder_services.complete_reminder(makerspace=space, reminder_id=row.pk,
                                        claim_token=claim.claim_token, now=now)
    assert list(discover_payments(space, now, 50, None)) == []
