"""Both online creation helpers forward exact labelled integer minor units."""
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.payments import checkout_provider, providers, services_mobile_razorpay
from apps.payments.models import Payment
from tests.census.test_ledger_census_D05 import money_world as money_world, raise_domain

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
ZERO_EXEMPTIONS = {
    "hosted": "No valid zero Payment exists; raise_priced zero cases prove this upstream for every charge domain.",
    "native": "No valid zero Payment exists; raise_priced zero cases prove this upstream for every charge domain.",
}


@pytest.mark.parametrize("operation", ("hosted", "native"))
@pytest.mark.parametrize("currency,amount,minor", [("usd", "1.24", 124),
    ("kwd", "1.25", 1250), ("jpy", "10", 10)])
def test_provider_creator_preserves_currency_and_exact_minor_amount(money_world, monkeypatch,
                                                                 operation, currency, amount, minor):
    w = money_world
    payment, _ = raise_domain(w, "loans", currency, amount)
    Payment.objects.filter(pk=payment.pk).update(provider="razorpay")
    payment.refresh_from_db()
    source = NS(vendor="razorpay", publishable_key="rzp_d05")
    provider = Mock()
    monkeypatch.setattr(providers, "get_provider", lambda key: provider)
    monkeypatch.setattr(services_mobile_razorpay, "get_provider", lambda key: provider)
    before = AuditLog.objects.count()
    if operation == "hosted":
        provider.create_checkout.return_value = NS(order_id="order_d05", checkout_url="https://example.test/pay")
        result = checkout_provider._create_checkout_via_provider(payment, source, "Loan", "https://example.test/return")
        assert result == "https://example.test/pay"
        assert provider.create_checkout.call_count == 1
        request = provider.create_checkout.call_args.args[1]
        assert (request.amount_minor, request.currency, request.reference, request.idempotency_key) == (
            minor, currency, str(payment.pk), "payment-checkout-" + str(payment.pk) + "-0")
        assert AuditLog.objects.count() == before
    else:
        provider.fetch_orders_by_receipt.return_value = []
        def order(source, **kwargs):
            return {"id": "order_d05", "status": "created", "receipt": kwargs["receipt"],
                    "notes": kwargs["notes"], "amount": kwargs["amount_minor"], "currency": kwargs["currency"]}
        provider.create_order.side_effect = order
        result = services_mobile_razorpay.create_mobile_order(payment, source, actor=w.actor)
        assert (result["amount_minor"], result["currency"], result["vendor"]) == (minor, currency.upper(), "razorpay")
        assert provider.create_order.call_count == 1
        assert provider.create_order.call_args.kwargs == {"amount_minor": minor, "currency": currency.upper(),
            "receipt": "sw-pay-" + str(payment.pk), "notes": {"payment_id": str(payment.pk), "makerspace_id": str(w.space.pk)}}
        assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == [
            "payment.mobile_order_created"]
    payment.refresh_from_db()
    assert (payment.amount, payment.currency, payment.external_order_id) == (Decimal(amount), currency, "order_d05")
    assert ZERO_EXEMPTIONS[operation].strip()
