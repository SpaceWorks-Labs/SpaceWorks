"""N3: a booking is cancelled while a refund outside every case is on its way, and that refund fails."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.bookings.models import Booking
from apps.events.programme_charges import close_charge
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.refund_policy import refundable_balance
from apps.payments.services_refund_cases import open_due_case
from apps.payments.services_refund_decisions import approve_case
from apps.payments.services_refund_webhooks import apply_stripe_refund_event
from apps.payments.services_refunds import refund_payment, settle_refund
from tests.events.orders_helpers import ticketed_event
from tests.payments.refund_case_helpers import booking, charge, member, policy, registration
from tests.payments.test_b14_refund_reversal import _event
from tests.payments.test_refunds import stripe_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def sent(monkeypatch):
    """A paid booking of 10.00 and a refund of `amount` the provider is still working on."""
    def make(slug, amount):
        space, staff = stripe_space(slug, monkeypatch, [{"id": f"re_{slug}", "status": "pending"},
                                                        {"id": f"re_{slug}_2", "status": "succeeded"}])
        policy(space, area="bookings", full=0, partial=0)
        row, payment = booking(space, member(f"{slug}-payer", space), amount="10.00", settle=False)
        Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE, stripe_payment_intent_id="pi_1",
                                                     provider=Payment.Provider.STRIPE)
        payment.refresh_from_db()
        return space, staff, row, payment, refund_payment(payment, amount=amount, reason="Kind gesture", actor=staff)
    return make


def _cancelled(row, payment, staff):
    Booking.objects.filter(pk=row.pk).update(status=Booking.Status.CANCELLED, cancelled_at=timezone.now())
    return open_due_case(payment, reason_code="booking_cancelled", actor=staff, cancelled_at=timezone.now())


def test_a_full_refund_that_fails_after_the_cancellation_comes_back_to_staff(sent, django_capture_on_commit_callbacks):
    space, staff, row, payment, refund = sent("full-pending", "10.00")
    assert _cancelled(row, payment, staff) is None  # its money counted as gone

    for name in ("evt_1", "evt_2"):
        apply_stripe_refund_event(space, _event(name, "failed", payment, refund), provider="raw")

    case = RefundCase.objects.get()
    assert (case.reason_code, case.status, case.due_amount) == ("provider_refund_failed", "approval_failed", Decimal("10"))
    assert case.refund_id == refund.pk and refundable_balance(payment) == Decimal("10")
    with django_capture_on_commit_callbacks(execute=True):
        approve_case(case, actor=staff)
    assert refundable_balance(payment) == 0
    assert Refund.objects.filter(payment=payment, status="succeeded").count() == 1


def test_a_refund_refused_at_once_beside_a_closed_deposit_comes_back_to_staff():
    """T3: the deposit was closed in the same seconds, when nothing seemed left on it."""
    space, event, staff, _ticket = ticketed_event(amount=0)
    payer = member("deposit-payer", space)
    place = registration(event, payer)
    payment = charge(space, payer, subject_type=Payment.SubjectType.EVENT_DEPOSIT, subject_id=place.pk)
    refund = Refund.objects.create(payment=payment, amount=payment.amount, currency="usd", created_by=staff,
                                   provider=Payment.Provider.STRIPE)
    assert close_charge(event=event, subject_type="event_deposit", subject_id=place.pk, actor=staff, payment_id=payment.pk,
                        reason_code="registration_cancelled", audit_action="event.deposit.closed") is None

    settle_refund(refund, external_refund_id=None, status=Refund.Status.FAILED, actor=staff)

    case = RefundCase.objects.get(payment=payment)
    assert (case.reason_code, case.status, case.due_amount) == ("provider_refund_failed", "approval_failed", payment.amount)


def test_a_partial_refund_that_fails_joins_the_waiting_case(sent):
    space, staff, row, payment, refund = sent("part-pending", "4.00")
    assert _cancelled(row, payment, staff).due_amount == Decimal("6")
    apply_stripe_refund_event(space, _event("evt_1", "failed", payment, refund), provider="raw")
    assert RefundCase.objects.get().due_amount == Decimal("10")


def test_the_cancellation_after_the_failure_is_still_offered(sent):
    space, staff, row, payment, refund = sent("fail-then-cancel", "4.00")
    apply_stripe_refund_event(space, _event("evt_1", "failed", payment, refund), provider="raw")
    assert RefundCase.objects.get().due_amount == Decimal("4")
    assert _cancelled(row, payment, staff).due_amount == Decimal("10")
    assert RefundCase.objects.count() == 1
