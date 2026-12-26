"""backend-B22 F5: a hosting invoice paid by a delayed Stripe method settles when the money arrives."""
from types import SimpleNamespace

import pytest
import stripe

from apps.managed_hosting import online


def _verify(monkeypatch, event_type, payment_status):
    monkeypatch.setattr(online.PlatformHostingBillingSettings, "current",
                        lambda: SimpleNamespace(secret=lambda _name: "whsec_test"))
    session = {"id": "cs_1", "payment_status": payment_status, "metadata": {"hosting_invoice_id": "5"},
               "amount_total": 100, "currency": "inr", "payment_intent": "pi_1"}
    monkeypatch.setattr(stripe.Webhook, "construct_event",
                        lambda *_args: {"type": event_type, "data": {"object": session}})
    return online.verify_stripe(b"{}", "signature")


def test_a_late_success_is_a_payment(monkeypatch):
    late = _verify(monkeypatch, "checkout.session.async_payment_succeeded", "paid")
    assert late == _verify(monkeypatch, "checkout.session.completed", "paid")
    assert (late["invoice_id"], late["amount_minor"], late["currency"], late["reference"]) == ("5", 100, "INR", "pi_1")


@pytest.mark.parametrize(("event_type", "payment_status"), [
    ("checkout.session.completed", "unpaid"),  # a failed delayed payment releases the page: test_b25_failed_async_checkout
    ("checkout.session.expired", "unpaid"), ("checkout.session.async_payment_succeeded", "unpaid"),
])
def test_nothing_else_settles_an_invoice(monkeypatch, event_type, payment_status):
    assert _verify(monkeypatch, event_type, payment_status) is None
