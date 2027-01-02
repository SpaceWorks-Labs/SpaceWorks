"""Ambiguous provider refunds retain their ledger receipt independently of the request."""

from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.core import lock_order
from apps.payments.models import Refund
from apps.payments.providers.stripe import StripeProvider
from apps.payments.services_refunds import refund_payment
from tests.payments.test_refund_case_decisions import approve, due_case
from tests.payments.test_refunds import FakeStripe, paid_deposit, refund_url, stripe_space
from tests.return_helpers import authenticated_client
from tests.tenant_migration.source_gate_helpers import close_gate

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments, pytest.mark.area_audit]


def assert_unknown_receipt(payment, staff):
    refund = Refund.objects.get(payment=payment)
    assert (refund.status, refund.external_refund_id) == (Refund.Status.PENDING, None)
    assert refund.dispatch_attempted_at is not None
    audit = AuditLog.objects.get(makerspace_id=payment.makerspace_id, action="payment.refund_requested",
                                 target_id=str(payment.pk), meta__outcome_unknown=True)
    assert audit.actor_id == staff.pk
    assert audit.meta["refund_id"] == refund.pk
    assert audit.meta["amount"] == str(refund.amount)
    assert lock_order._write_admission_observer.findings == []


@pytest.mark.parametrize("via_case", [False, True])
def test_unknown_refund_receipt_survives_direct_request_and_case_callback(monkeypatch, via_case):
    space, staff = stripe_space("red70-unknown", monkeypatch, [TimeoutError("read timed out")])
    if via_case:
        case = due_case(space, "red70-unknown", status="paid_online", provider="stripe",
                        stripe_payment_intent_id="pi_red70_case")
        payment = case.payment
        response = approve(staff, case, {})
        assert response.data["status"] == "approved"
    else:
        payment = paid_deposit(space, staff, intent="pi_red70_direct")
        response = authenticated_client(staff).post(refund_url(payment), {"amount": "10.00"}, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None)
    assert len(FakeStripe.calls) == 1
    assert_unknown_receipt(payment, staff)


def test_unknown_refund_receipt_commits_when_source_freezes_during_provider_call(monkeypatch):
    space, staff = stripe_space("red70-frozen-money", monkeypatch, [])
    payment = paid_deposit(space, staff, intent="pi_red70_frozen")
    calls = []

    def freeze_then_timeout(self, source, request):
        calls.append(request.idempotency_key)
        close_gate(space, staff)
        raise TimeoutError("read timed out")

    monkeypatch.setattr(StripeProvider, "create_refund", freeze_then_timeout)
    refund = refund_payment(payment, amount=Decimal("10.00"), reason="", actor=staff)
    assert calls == [f"payment-refund-{refund.pk}"]
    assert_unknown_receipt(payment, staff)
