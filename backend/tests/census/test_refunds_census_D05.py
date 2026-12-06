"""Every charge domain shares exact online/offline partial/full/refusal money rules."""
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.availability import CHARGE_DOMAINS
from apps.payments.exceptions_refunds import RefundNotAllowed
from apps.payments.models import Payment, PaymentDocument, Refund
from apps.payments.reconciliation import mark_offline
from apps.payments.services_refunds import refund_payment
from apps.payments.services_refunds_offline import record_offline_refund
from tests.census.test_ledger_census_D05 import money_world as money_world, raise_domain

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


def settled(world, domain, currency, online):
    payment, _ = raise_domain(world, domain, currency, "10")
    if online:
        # Fixture a previously captured provider charge; no provider or permission check is mocked.
        Payment.objects.filter(pk=payment.pk).update(provider="stripe", status="paid_online",
                                                      stripe_payment_intent_id="pi_d05")
        payment.refresh_from_db()
    else:
        payment = mark_offline(payment, world.actor, settlement={
            "method": "cash", "reference": "D05 received", "received_at": timezone.now()})
    return payment


def send(payment, amount, actor, online):
    if online:
        return refund_payment(payment, amount=amount, reason="D05 refund", actor=actor)
    return record_offline_refund(payment, amount=amount, reason="D05 refund", actor=actor,
        receipt={"method": "cash", "reference": "D05 returned", "refunded_at": timezone.now()})


@pytest.fixture
def provider(monkeypatch):
    from apps.payments import services_refunds as module
    double = Mock()
    double.create_refund.side_effect = lambda source, request: NS(
        refund_id="re_d05_" + request.reference, status="succeeded")
    # Only the outbound provider boundary is replaced; amount/balance/authority stay real.
    monkeypatch.setattr(module, "source_for_payment", lambda payment: NS())
    monkeypatch.setattr(module, "get_provider", lambda name: double)
    return double


@pytest.mark.parametrize("domain", CHARGE_DOMAINS)
@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
@pytest.mark.parametrize("online", (False, True), ids=("cash", "online"))
def test_partial_then_remaining_full_then_over_refund(money_world, provider, domain, currency, online):
    w = money_world
    payment = settled(w, domain, currency, online)
    before = AuditLog.objects.count()
    first = send(payment, Decimal("4"), w.actor, online)
    assert (first.amount, first.currency, first.status, first.provider) == (
        Decimal("4"), currency, "succeeded", "stripe" if online else "manual")
    assert Refund.counted_total(payment) == Decimal("4")
    assert Refund.objects.filter(payment=payment).count() == 1
    second = send(payment, Decimal("6"), w.actor, online)
    assert (second.amount, second.currency, second.status) == (Decimal("6"), currency, "succeeded")
    assert Refund.counted_total(payment) == payment.amount == Decimal("10")
    action = "payment.refunded" if online else "payment.refund_recorded"
    # Both refund services issue a credit note per succeeded refund (documents._issue).
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == [
        action, "payment.document_issued", action, "payment.document_issued"]
    notes = PaymentDocument.objects.filter(payment=payment, kind="credit_note").order_by("pk")
    assert list(notes.values_list("refund_id", "amount", "currency")) == [
        (first.pk, Decimal("4"), currency), (second.pk, Decimal("6"), currency)]
    saved = list(Refund.objects.filter(payment=payment).order_by("pk").values())
    saved_notes = list(notes.values())
    with pytest.raises(RefundNotAllowed) as refused:
        send(payment, Decimal("1"), w.actor, online)
    assert (refused.value.status_code, refused.value.detail["code"]) == (400, "refund_exceeds_balance")
    assert list(Refund.objects.filter(payment=payment).order_by("pk").values()) == saved
    assert list(notes.values()) == saved_notes
    assert AuditLog.objects.count() == before + 4
    payment.refresh_from_db()
    assert (payment.status, payment.amount, payment.currency) == (
        "paid_online" if online else "paid_offline", Decimal("10"), currency)
    if online:
        factor = {"usd": 100, "kwd": 1000, "jpy": 1}[currency]
        assert [(call.args[1].amount_minor, call.args[1].currency)
                for call in provider.create_refund.call_args_list] == [(4 * factor, currency), (6 * factor, currency)]
    else:
        provider.create_refund.assert_not_called()
        assert list(Refund.objects.filter(payment=payment).order_by("pk").values_list(
            "method", "reference")) == [("cash", "D05 returned"), ("cash", "D05 returned")]


@pytest.mark.parametrize("currency,amount", [("usd", "0"), ("usd", "0.001"),
    ("kwd", "0.255"), ("jpy", "0.5"), ("jpy", "0"), ("kwd", "0")])
def test_online_zero_or_subminor_refund_is_refused_without_rows_or_audit(money_world, provider, currency, amount):
    payment = settled(money_world, "loans", currency, True)
    before = AuditLog.objects.count()
    with pytest.raises(RefundNotAllowed) as refused:
        send(payment, Decimal(amount), money_world.actor, True)
    assert (refused.value.status_code, refused.value.detail["code"]) == (400, "refund_amount_invalid")
    assert Refund.objects.filter(payment=payment).count() == 0
    assert AuditLog.objects.count() == before
    provider.create_refund.assert_not_called()


@pytest.mark.parametrize("domain", CHARGE_DOMAINS)
@pytest.mark.parametrize("currency,factor", [("usd", 100), ("kwd", 1000), ("jpy", 1)])
def test_reserved_refunds_cap_entitlements_and_match_webhooks_without_moving_money(money_world, domain,
                                                                                 currency, factor):
    from apps.payments.price_drop.shares import capped
    from apps.payments.refund_policy import assess, refundable_balance
    from apps.payments.services_refund_partial import add_due_share
    from apps.payments.services_refund_webhooks import _match_refund
    from apps.payments.services_refunds import _open_refund
    payment = settled(money_world, domain, currency, True)
    reserved = _open_refund(payment, amount=Decimal(4), reason="Pending provider answer", actor=money_world.actor)
    assert (reserved.amount, reserved.status, Refund.counted_total(payment)) == (Decimal(4), "pending", Decimal(4))
    assert refundable_balance(payment) == Decimal(6)
    assert _match_refund(payment, "re_unbound", 4 * factor).pk == reserved.pk
    assert _match_refund(payment, "re_wrong", 5 * factor) is None
    assert capped(payment, Decimal(99)) == Decimal(6)
    assert capped(payment, Decimal(-1)) == Decimal(0)
    due, facts = assess(payment, reason_code="event_cancelled")
    assert (due, facts["currency"], Decimal(facts["balance"])) == (Decimal(6), currency, Decimal(6))
    before = AuditLog.objects.count()
    case = add_due_share(payment, amount=Decimal(4), reason_code="staff_cancelled", actor=money_world.actor)
    assert (case.due_amount, case.status) == (Decimal(4), "open")
    expanded = add_due_share(payment, amount=Decimal(6), reason_code="staff_cancelled", actor=money_world.actor)
    assert (expanded.pk, expanded.due_amount, expanded.status) == (case.pk, Decimal(6), "open")
    assert add_due_share(payment, amount=Decimal(0), reason_code="staff_cancelled", actor=money_world.actor) is None
    assert Refund.objects.filter(payment=payment).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == [
        "payment.refund_case_opened", "payment.refund_case_updated"]


@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
def test_price_drop_math_caps_zero_partial_and_full_shares(money_world, currency):
    from apps.payments.price_drop.shares import by_total, by_unit, standing
    payment = settled(money_world, "loans", currency, True)
    before = AuditLog.objects.count()
    assert by_total(payment, "item:1", before=Decimal(10), after=Decimal(10)) is None
    assert by_total(payment, "item:1", before=Decimal(10), after=Decimal(4)) == (Decimal(10), Decimal(6))
    assert by_total(payment, "item:1", before=Decimal(10), after=Decimal(0)) == (Decimal(10), Decimal(10))
    assert by_unit(payment, "item:1", before=Decimal(10), after=Decimal(4), paid=Decimal(5)) == (Decimal(10), Decimal(3))
    assert standing(Decimal(10), [{"after": "4", "share": "6"}]) == (Decimal(4), Decimal(6))
    assert Refund.objects.filter(payment=payment).count() == 0
    assert AuditLog.objects.count() == before
