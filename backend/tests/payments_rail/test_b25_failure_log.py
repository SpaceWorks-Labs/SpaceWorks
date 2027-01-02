"""backend-B25 F3: a failed provider call leaves a log line with ids and codes, never the message."""
import logging
from types import SimpleNamespace as NS
from unittest.mock import Mock

import stripe

from apps.payments.providers import PaymentsUnavailable
from apps.payments_rail import provider_poll as poll
from apps.payments_rail.failure_log import log_provider_failure

SECRET = "sk_live_must_not_be_logged"


def refused():
    error = stripe.AuthenticationError(f"Invalid API Key provided: {SECRET}", code="api_key_expired")
    try:
        raise PaymentsUnavailable("Payments are unavailable.") from error
    except PaymentsUnavailable as exc:
        return exc


def test_the_providers_own_code_and_our_ids_are_logged(caplog):
    with caplog.at_level(logging.WARNING):
        log_provider_failure(logging.getLogger("apps.payments_rail"), "payment_checkout_failed", refused(),
                             payment_id=41)
    record, = caplog.records
    assert (record.payment_id, record.error_class, record.error_code) == (41, "AuthenticationError", "api_key_expired")
    assert record.getMessage() == (
        "payment_checkout_failed payment_id=41 error_class=AuthenticationError error_code=api_key_expired")
    assert SECRET not in caplog.text


def test_the_gateway_poll_reports_a_provider_failure(monkeypatch, caplog):
    client = Mock()
    client.v1.checkout.sessions.retrieve.side_effect = stripe.APIConnectionError(SECRET)
    monkeypatch.setattr("apps.payments.stripe_client.build_client", Mock(return_value=client))
    payment = NS(pk=9, Provider=NS(RAZORPAY="razorpay"), provider="stripe", stripe_checkout_session_id="cs_9",
                 external_order_id="")
    with caplog.at_level(logging.WARNING):
        assert poll.poll_checkout(payment, NS(provider="raw")) is None
    record, = caplog.records
    assert (record.levelname, record.payment_id, record.error_class) == ("WARNING", 9, "APIConnectionError")
    assert SECRET not in caplog.text
