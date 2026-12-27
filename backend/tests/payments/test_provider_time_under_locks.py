"""While a checkout holds its rows, all provider calls share one short time and none is repeated. No database."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.payments import provider_time, stripe_client
from apps.payments.providers import razorpay
from apps.payments.providers.base import PaymentsUnavailable as ProviderUnavailable
from apps.payments.resolution import PaymentSource


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(value=100.0)
    monkeypatch.setattr(provider_time, "monotonic", lambda: now.value)
    return now


@pytest.fixture
def stripe(monkeypatch):
    module = SimpleNamespace(StripeClient=Mock(), RequestsClient=Mock())
    monkeypatch.setattr(stripe_client, "_stripe_module", lambda: module)
    return module


def test_stripe_calls_under_the_locks_share_eight_seconds_and_are_not_repeated(clock, stripe):
    with provider_time.locked_provider_time():
        clock.value += 60  # waiting for the locks does not use up the provider's time
        stripe_client.new_client("sk")
        assert sum(stripe.RequestsClient.call_args.kwargs["timeout"]) == provider_time.LOCKED_SECONDS == 8
        assert stripe.StripeClient.call_args.kwargs["max_network_retries"] == 0
        clock.value += 5
        stripe_client.new_client("sk")
        assert sum(stripe.RequestsClient.call_args.kwargs["timeout"]) == pytest.approx(3)
        clock.value += 2.5
        with pytest.raises(stripe_client.PaymentsUnavailable):
            stripe_client.new_client("sk")


def test_outside_the_locks_the_usual_limits_stay(clock, stripe):
    with provider_time.locked_provider_time():
        pass
    stripe_client.new_client("sk")
    assert stripe.RequestsClient.call_args.kwargs["timeout"] == stripe_client.STRIPE_TIMEOUT_SECONDS
    assert stripe.StripeClient.call_args.kwargs["max_network_retries"] == stripe_client.STRIPE_NETWORK_RETRIES


def test_razorpay_calls_under_the_locks_share_the_same_time(clock, monkeypatch):
    asked = []

    def urlopen(_request, *, timeout):
        asked.append(timeout)
        clock.value += 3
        raise TimeoutError

    monkeypatch.setattr(razorpay.urllib.request, "urlopen", urlopen)
    source = PaymentSource("raw", "secret", "whsec", publishable_key="key")

    def call():
        with pytest.raises(ProviderUnavailable):
            razorpay.RazorpayProvider()._request(source, "GET", "/orders")

    with provider_time.locked_provider_time():
        for _ in range(4):
            call()
    call()
    assert asked == [8, 5, 2, razorpay.TIMEOUT_SECONDS]
