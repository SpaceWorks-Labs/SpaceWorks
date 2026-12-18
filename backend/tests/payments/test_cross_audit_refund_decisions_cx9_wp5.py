"""A refund case reserves entitlement; only an admitted staff decision moves money."""
from decimal import Decimal
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.services_refund_cases import request_refund
from tests.payments.ledger_fixtures_cx11b_g5 import refund_receipt, seed, settled
from tests.payments.route_support_cx11b_g5 import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (Payment, Refund, RefundCase, AuditLog))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_zero_refund_keeps_exact_field_validation_and_writes_nothing(native):
    s = seed(native)
    settled(s)
    case = request_refund(s.payment, member=s.payer, reason="Refund please")
    before = snapshot()
    with no_domain_writes():
        response = s.client.post(f"/api/v1/admin/makerspace/{s.space.pk}/refund-cases/{case.pk}/approve",
            {"amount": "0", "receipt": refund_receipt()}, format="json")
    assert response.status_code == 400
    assert response.json() == {"amount": ["Ensure this value is greater than or equal to 0.001."]}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("amount,receipt,status,code", [
    ("0.001", True, 400, "refund_amount_invalid"),
    ("100.01", True, 409, "refund_exceeds_balance"),
    ("25", False, 400, "refund_receipt_required"),
])
def test_invalid_approval_leaves_case_money_and_audit_unchanged(native, amount, receipt, status, code, monkeypatch):
    s = seed(native)
    settled(s)
    provider = Mock(side_effect=AssertionError("An offline case must never call the provider"))
    monkeypatch.setattr("apps.payments.services_refunds.get_provider", provider)
    case = request_refund(s.payment, member=s.payer, reason="تعذر الحضور 🔧")
    assert (case.status, case.refund_id, Refund.objects.count()) == ("open", None, 0)
    assert Payment.objects.get(pk=s.payment.pk).status == "paid_offline"
    before = snapshot()
    body = {"amount": amount, "keep_membership": True}
    if receipt:
        body["receipt"] = refund_receipt()
    with no_domain_writes():
        response = s.client.post(f"/api/v1/admin/makerspace/{s.space.pk}/refund-cases/{case.pk}/approve",
                                 body, format="json")
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert snapshot() == before
    provider.assert_not_called()


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("decision", ["approve", "decline"])
def test_decision_replay_is_exactly_once_and_decline_never_moves_money(native, decision, monkeypatch):
    s = seed(native)
    settled(s)
    provider = Mock(side_effect=AssertionError("Offline decisions never call providers"))
    monkeypatch.setattr("apps.payments.services_refunds.get_provider", provider)
    case = request_refund(s.payment, member=s.payer, reason="Refund please")
    url = f"/api/v1/admin/makerspace/{s.space.pk}/refund-cases/{case.pk}/{decision}"
    body = {"amount": "25.00", "receipt": refund_receipt(), "keep_membership": True, "note": "قرار 🔧"}
    if decision == "decline":
        body = {"note": body["note"]}
    first = s.client.post(url, body, format="json")
    assert first.status_code == 200
    case.refresh_from_db()
    assert case.status == ("approved" if decision == "approve" else "declined")
    assert case.decision_note == "قرار 🔧"
    assert Refund.objects.filter(payment=s.payment).count() == (1 if decision == "approve" else 0)
    if decision == "approve":
        refund = Refund.objects.get(payment=s.payment)
        assert (refund.amount, refund.currency, refund.provider, refund.status, refund.reference) == (
            Decimal("25"), "inr", "manual", "succeeded", "G5-REFUND")
    action = "payment.refund_case_approved" if decision == "approve" else "payment.refund_case_declined"
    assert AuditLog.objects.filter(action=action).count() == 1
    before = snapshot()
    with no_domain_writes():
        replay = s.client.post(url, body, format="json")
    assert (replay.status_code, replay.json()["code"]) == (409, "refund_case_closed")
    assert snapshot() == before
    provider.assert_not_called()
