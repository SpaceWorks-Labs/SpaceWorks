"""B14-F2 (decision 2198): a refund reported as failed after it was recorded as sent."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import PaymentDocument, Refund, RefundCase
from apps.payments.refund_policy import refundable_balance
from apps.payments.services_refund_decisions import approve_case
from apps.payments.services_refund_webhooks import apply_stripe_refund_event
from apps.payments.services_refunds import refund_payment
from tests.payments.test_refunds import paid_deposit, stripe_space

pytestmark = pytest.mark.django_db


def _event(event_id, status, payment, refund):
    kind = "refund.failed" if status == "failed" else "refund.updated"
    return {"id": event_id, "type": kind, "data": {"object": {
        "id": refund.external_refund_id, "payment_intent": payment.stripe_payment_intent_id, "status": status,
        "amount": 400, "metadata": {"refund_id": str(refund.pk), "payment_id": str(payment.pk)}}}}


def _sent(slug, monkeypatch):
    space, staff = stripe_space(slug, monkeypatch, [{"id": f"re_{slug}", "status": "succeeded"}])
    payment = paid_deposit(space, staff)
    refund = refund_payment(payment, amount="4.00", reason="Returned early", actor=staff)
    assert refundable_balance(payment) == Decimal("6.00")
    return space, payment, refund


def test_late_failure_amends_the_refund_reopens_the_balance_and_tells_staff(monkeypatch):
    space, payment, refund = _sent("late-fail", monkeypatch)

    apply_stripe_refund_event(space, _event("evt_fail", "failed", payment, refund), provider="raw")
    # A replay under a new id and the older success arriving late must both change nothing.
    apply_stripe_refund_event(space, _event("evt_again", "failed", payment, refund), provider="raw")
    apply_stripe_refund_event(space, _event("evt_old", "succeeded", payment, refund), provider="raw")

    refund.refresh_from_db()
    assert refund.status == Refund.Status.SUCCEEDED  # the settled row is never edited
    correction = Refund.objects.get(amends=refund)
    assert correction.status == Refund.Status.FAILED
    assert refundable_balance(payment) == Decimal("10.00")
    case = RefundCase.objects.get(payment=payment)
    assert case.status == RefundCase.Status.APPROVAL_FAILED and case.refund_id == correction.pk
    assert AuditLog.objects.filter(action="payment.refund_reversed_by_provider").count() == 1
    notes = list(PaymentDocument.objects.filter(refund=refund))
    assert notes  # the loop below must have something to check
    for note in notes:
        assert PaymentDocument.objects.filter(reverses=note).exists()


@pytest.mark.parametrize("due, expected", [("0.00", "4.00"), ("3.00", "7.00")])
def test_the_failed_amount_is_added_to_the_case_that_was_already_open(monkeypatch, due, expected,
                                                                          django_capture_on_commit_callbacks):
    space, staff = stripe_space(f"joined-{due[0]}", monkeypatch, [
        {"id": f"re_join{due[0]}", "status": "succeeded"}, {"id": f"re_again{due[0]}", "status": "succeeded"}])
    payment = paid_deposit(space, staff)
    refund = refund_payment(payment, amount="4.00", reason="Returned early", actor=staff)
    case = RefundCase.objects.create(payment=payment, kind=RefundCase.Kind.REQUEST, area="",
                                     reason_code=RefundCase.ReasonCode.MEMBER_REQUEST, due_amount=Decimal(due))

    apply_stripe_refund_event(space, _event(f"evt_join{due[0]}", "failed", payment, refund), provider="raw")

    case.refresh_from_db()
    assert case.due_amount == Decimal(expected) and case.status == RefundCase.Status.APPROVAL_FAILED
    logged = AuditLog.objects.get(action="payment.refund_case_updated", meta__case_id=case.pk)
    assert Decimal(logged.meta["due_amount"]) == Decimal(expected)
    with django_capture_on_commit_callbacks(execute=True):  # the provider is asked after the commit
        approve_case(case, actor=staff)
    assert Refund.objects.get(external_refund_id=f"re_again{due[0]}").amount == Decimal(expected)


def test_failure_delivered_first_needs_no_amendment(monkeypatch):
    space, staff = stripe_space("fail-first", monkeypatch, [{"id": "re_first", "status": "pending"}])
    payment = paid_deposit(space, staff)
    refund = refund_payment(payment, amount="4.00", reason="x", actor=staff)

    apply_stripe_refund_event(space, _event("evt_fail", "failed", payment, refund), provider="raw")
    apply_stripe_refund_event(space, _event("evt_old", "succeeded", payment, refund), provider="raw")

    refund.refresh_from_db()
    assert refund.status == Refund.Status.FAILED
    assert Refund.objects.filter(payment=payment).count() == 1
    assert refundable_balance(payment) == Decimal("10.00")
    case = RefundCase.objects.get(payment=payment)  # and staff decide about it again
    assert (case.status, case.refund_id, case.due_amount) == ("approval_failed", refund.pk, Decimal("4.00"))
