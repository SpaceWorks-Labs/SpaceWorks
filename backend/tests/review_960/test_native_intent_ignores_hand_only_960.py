"""REVIEW-960 F1: the hand_only / free plan rule is enforced only in `create_checkout_url`; the native
(mobile) intent path mints a live provider intent for the same plan debt."""
from types import SimpleNamespace

import pytest

from apps.payments import services_mobile, stripe_client
from apps.payments.models import Payment
from apps.payments.stripe_client import PaymentsUnavailable
from apps.makerspaces.membership_term_charges import raise_term_start
from tests.makerspaces.test_plan_payment_modes_960 import setup

pytestmark = pytest.mark.django_db(transaction=True)


def test_mobile_intent_is_refused_for_a_hand_only_plan(monkeypatch):
    monkeypatch.setattr("apps.payments.availability.online_payments_enabled", lambda *a, **k: True)
    monkeypatch.setattr("apps.makerspaces.membership_payments._schedule_checkout", lambda payment: None)
    _, manager, _, _, term = setup("rev960-native", "hand_only")
    payment = raise_term_start(manager, term)
    created = []
    monkeypatch.setattr(services_mobile, "_claim_provider", lambda payment: None)
    monkeypatch.setattr(services_mobile, "_intent_params", lambda payment: {})
    monkeypatch.setattr(services_mobile, "source_for_payment", lambda payment: SimpleNamespace(
        publishable_key="pk_test_x", vendor=Payment.Provider.STRIPE))
    monkeypatch.setattr(stripe_client, "create_payment_intent",
                        lambda *a, **k: created.append(k) or {"id": "pi_960", "client_secret": "cs_960"})
    with pytest.raises(PaymentsUnavailable):
        services_mobile.create_mobile_intent(payment.pk, actor=manager)
    assert created == [], "a provider PaymentIntent was minted for a hand_only plan's debt"
