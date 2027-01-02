"""backend-B25: a hosting session is a real SDK object, which has no `.get`."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
import stripe

from apps.managed_hosting import online

KEY = "sk_test_unused"


@pytest.mark.parametrize("state,expected", [("open", "https://pay.invalid/1"), ("expired", None)])
def test_a_live_hosting_session_is_read_from_the_sdk_object(monkeypatch, state, expected):
    session = stripe.checkout.Session.construct_from(
        {"status": state, "url": "https://pay.invalid/1", "amount_total": 500, "currency": "inr"}, KEY)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value=session))
    settings_row = NS(secret=lambda name: KEY)
    assert online._stripe_live(settings_row, "cs_1", NS(amount_minor=500, currency="INR")) == expected
