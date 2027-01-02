"""backend-B25-r3 F1: an in-app payment is followed from when it was opened, not from the debt's age."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import stripe
from django.utils import timezone

from apps.payments import app_open, debits, gateway_poll, resolution, stripe_client
from apps.payments.models import Payment
from apps.payments_rail import provider_poll


def _row(**values):
    return SimpleNamespace(**{"pk": 1, "status": Payment.Status.PENDING, "provider": "stripe",
                              "Provider": Payment.Provider, "stripe_checkout_session_id": None,
                              "external_order_id": None, "stripe_payment_intent_id": "pi_1", **values})


@pytest.mark.parametrize(("status", "abandoned"), [("processing", False), ("requires_payment_method", True)])
def test_a_processing_intent_is_never_given_up(monkeypatch, status, abandoned):
    intent = stripe.PaymentIntent.construct_from({"id": "pi_1", "status": status}, "sk_test_unused")
    monkeypatch.setattr(stripe_client, "retrieve_payment_intent", lambda *_: intent)
    monkeypatch.setattr(resolution, "source_for_payment", lambda _payment: SimpleNamespace(provider="raw"))
    monkeypatch.setattr(gateway_poll, "_opened_at", lambda _payment: timezone.now() - timedelta(days=8))
    abandon = Mock(return_value=True)
    monkeypatch.setattr(gateway_poll, "_abandon", abandon)
    started = Mock()  # decision 2319: a running debit is also noted, so nothing else cancels the charge
    monkeypatch.setattr(debits, "record_started", started)
    monkeypatch.setattr(debits, "note_failed", Mock(), raising=False)
    gateway_poll._poll_attempt(_row(makerspace_id=1), timezone.now())
    assert abandon.called == abandoned
    assert started.called != abandoned
    assert provider_poll.poll_checkout(_row(), SimpleNamespace(provider="raw")).processing != abandoned


def test_the_week_counts_from_app_opens_too():
    assert {"payment.mobile_intent_created", "payment.mobile_order_created",
            "payment.mobile_checkout_opened"} <= set(gateway_poll.OPENED_ACTIONS)


def test_opening_again_resumes_a_stopped_poll(monkeypatch):
    record = Mock()
    monkeypatch.setattr(app_open.audit, "record", record)
    row = _row(stripe_checkout_session_expired_at=timezone.now(), makerspace=None, save=Mock())
    app_open.record_app_open(row, actor=None)
    assert row.stripe_checkout_session_expired_at is None and row.save.call_count == 1
    assert record.call_args.args[1] == "payment.mobile_checkout_opened"
