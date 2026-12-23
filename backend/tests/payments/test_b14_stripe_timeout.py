"""backend-B14 F3: every Stripe client is built with an explicit timeout. No database."""

from unittest.mock import Mock

import stripe

from apps.payments import stripe_client
from apps.payments.resolution import PaymentSource


def test_every_client_carries_the_timeout(monkeypatch):
    client = Mock()
    monkeypatch.setattr(stripe, "StripeClient", client)
    stripe_client.build_client(PaymentSource("raw", "sk_test_b14", "whsec_b14"))
    options = client.call_args.kwargs
    assert options["api_key"] == "sk_test_b14"
    assert options["max_network_retries"] == stripe_client.STRIPE_NETWORK_RETRIES
    assert options["http_client"]._timeout == stripe_client.STRIPE_TIMEOUT_SECONDS


def test_a_test_double_without_an_http_client_still_builds(monkeypatch):
    double = Mock(spec=["StripeClient"])
    monkeypatch.setattr(stripe_client, "_stripe_module", lambda: double)
    stripe_client.new_client("sk_test_b14")
    double.StripeClient.assert_called_once_with(api_key="sk_test_b14")
