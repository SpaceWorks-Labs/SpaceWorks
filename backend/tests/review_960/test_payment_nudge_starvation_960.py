"""REVIEW-960 F3: payment-pending / application-waiting discovery does not drop already-scheduled subjects
BEFORE the per-sweep limit (payments/reminders.py does, with an explicit comment), so the oldest `limit` rows
shadow every newer one forever."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone

from apps.integrations import reminder_nudges
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.membership_term_charges import raise_term_start
from apps.operations.models_reminders import ReminderSchedule
from apps.payments.models import Payment
from tests.makerspaces.test_membership_plans import member
from tests.makerspaces.test_plan_payment_modes_960 import setup

pytestmark = pytest.mark.django_db(transaction=True)


def test_payment_pending_discovery_skips_subjects_that_already_have_a_schedule():
    space, manager, first, plan, term = setup("rev960-nudge", "online_or_hand")
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.lifecycle_mail"})
    space.save()
    terms = [term]
    for index in range(2):
        terms.append(create_term(manager, member(f"rev960-extra-{index}", space), plan,
                                 starts_at=datetime(2026, 10, 21, 12, tzinfo=UTC), price=plan.amount))
    payments = [raise_term_start(manager, t) for t in terms]
    assert all(p is not None for p in payments)
    now = timezone.now()
    for age, payment in zip((9, 8, 7), payments):  # oldest first
        Payment.objects.filter(pk=payment.pk).update(created_at=now - timedelta(days=age))
    for payment in payments[:2]:  # the two oldest were already reminded (completed schedule rows)
        stamp = now - timedelta(days=1)
        ReminderSchedule.objects.create(
            makerspace=space, source="membership.payment_pending", subject=str(payment.pk), kind="payment_pending",
            offset_seconds=0, due_at=stamp, remind_at=stamp, state="completed", claim_token=uuid.uuid4(),
            claimed_at=stamp, completed_at=stamp)
    found = [s.subject for s in reminder_nudges.discover_payments(space, now, 2, UTC)]
    assert str(payments[2].pk) in found, f"newest pending payment starved behind already-reminded ones: {found}"
