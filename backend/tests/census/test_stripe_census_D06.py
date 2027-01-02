"""Inject SDK failures below real Stripe adapters and authoritative pollers."""
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import stripe

from apps.payments import stripe_client
from apps.payments.providers.stripe import StripeProvider
from apps.payments.providers.base import (
    CheckoutRequest, PaymentsUnavailable, ProviderOutcomeUnknown, RefundRequest,
)
from apps.payments.resolution import PaymentSource
from apps.payments_rail import provider_poll
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.faults_census_D06 import FAULTS, assert_sanitized

pytestmark = pytest.mark.area_payments
SOURCE = PaymentSource("raw", "sk_census", "whsec_census", publishable_key="pk_census")


class StripeContractFailure(AssertionError):
    pass


def sdk_for(monkeypatch, site, fault):
    sdk = Mock()
    path = site.callee.split(".v1.", 1)[1]
    selected = sdk.v1
    for segment in path.split("."):
        selected = getattr(selected, segment)
    if fault == "malformed":
        selected.return_value = {}
    elif fault == "http_503":
        selected.side_effect = stripe.APIError("Unavailable", http_status=503)
    else:
        selected.side_effect = stripe.APIConnectionError("Census " + fault)
    # Retrieval after a failed cancel/expire must also be non-authoritative.
    if site.owner in {"cancel_payment_intent", "expire_checkout_session"}:
        fallback = sdk.v1.payment_intents.retrieve if site.owner.startswith("cancel") else sdk.v1.checkout.sessions.retrieve
        fallback.return_value = {}
    monkeypatch.setattr(stripe_client, "build_client", lambda _: sdk)
    return selected


@pytest.mark.parametrize("site", sites_for("stripe_checkout"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_stripe_checkout_failure(site, fault, monkeypatch):
    selected = sdk_for(monkeypatch, site, fault)
    retry = site.ordinal == 2  # the one retry after Stripe says the key is held by the earlier form of the request
    if retry:
        answer = selected.side_effect or selected.return_value
        selected.side_effect = [stripe.IdempotencyError("held"), answer]
    request = CheckoutRequest(100, "inr", "Census", "census", "https://space.invalid/ok",
                              "https://space.invalid/cancel", {}, "census-checkout")
    error = None
    try:
        StripeProvider().create_checkout(SOURCE, request)
    except Exception as exc:
        error = exc
    # A failed call is never repeated by us, and the retry keeps the key, so no second page can be opened.
    assert selected.call_count == (2 if retry else 1)
    assert [call.kwargs["options"] for call in selected.call_args_list] == (
        [{"idempotency_key": "census-checkout"}] * selected.call_count)
    assert ("payment_intent_data" in selected.call_args.kwargs["params"]) is not retry
    if type(error) is not PaymentsUnavailable:
        raise StripeContractFailure(f"expected PaymentsUnavailable, got {type(error).__name__}")
    # StripeProvider.create_checkout deliberately omits SDK exception text;
    # only a successful response missing its URL has that explanatory message.
    assert str(error) == ("Stripe did not return a Checkout URL." if fault == "malformed" else "")


@pytest.mark.parametrize("site", sites_for("stripe_refund"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_stripe_refund_failure(site, fault, monkeypatch):
    selected = sdk_for(monkeypatch, site, fault)
    request = RefundRequest("pi_census", 100, "inr", "refund", "refund-census", {})
    expected = ProviderOutcomeUnknown if fault == "malformed" else PaymentsUnavailable
    with pytest.raises(expected) as caught:
        StripeProvider().create_refund(SOURCE, request)
    selected.assert_called_once()
    assert type(caught.value) is expected
    assert str(caught.value) == ("Stripe did not return a refund id." if fault == "malformed"
                                 else "Stripe rejected the refund.")
    assert selected.call_args.kwargs["options"] == {"idempotency_key": "refund-census"}


def _close_parameters():
    for site in sites_for("stripe_close"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(_close_parameters()))
def test_stripe_close_requires_authoritative_acceptance(site, fault, monkeypatch):
    selected = sdk_for(monkeypatch, site, fault)
    result = getattr(stripe_client, site.owner)(SOURCE, "census")
    selected.assert_called_once()
    if result is not False:
        raise StripeContractFailure(f"uncertain cancellation returned {result!r}")


def _poll_parameters():
    for site in sites_for("stripe_poll"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(_poll_parameters()))
def test_stripe_poll_preserves_unknown_outcome(site, fault, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    selected = sdk_for(monkeypatch, site, fault)
    payment = SimpleNamespace(pk=11, provider="stripe", Provider=SimpleNamespace(RAZORPAY="razorpay"),
        stripe_checkout_session_id="cs_census", stripe_payment_intent_id="pi_census")
    refund = SimpleNamespace(pk=12, provider="stripe", payment=payment, external_refund_id="re_census")
    if site.owner == "_stripe_checkout":
        result = provider_poll.poll_checkout(payment, SOURCE)
        event, field, pk = "gateway_poll_checkout_failed", "payment_id", 11
    else:
        lookup = site.owner == "_find_stripe_refund"
        result = (provider_poll.find_refund if lookup else provider_poll.poll_refund)(refund, SOURCE)
        event = "gateway_poll_refund_lookup_failed" if lookup else "gateway_poll_refund_failed"
        field, pk = "refund_id", 12
    selected.assert_called_once()
    logs = [(r.getMessage().split(" ")[0], getattr(r, field, None)) for r in caplog.records
            if r.name == provider_poll.__name__]
    for record in (r for r in caplog.records if r.name == provider_poll.__name__):
        # decision 2211: our id, the exception class and the provider's code, never the exception's own words
        assert record.getMessage() == (f"{event} {field}={pk} error_class={record.error_class} "
                                       f"error_code={record.error_code}")
    if result is not None or logs != [(event, pk)]:
        raise StripeContractFailure(f"expected unknown + {(event, pk)!r}; got {result!r}, {logs!r}")
    assert_sanitized(caplog.records)
    if site.owner == "_find_stripe_refund":
        selected.reset_mock()
        expected = {
            "malformed": ValueError, "http_503": stripe.APIError,
            "timeout": stripe.APIConnectionError, "connection": stripe.APIConnectionError,
        }[fault]
        with pytest.raises(expected) as refused:
            provider_poll.find_refund(refund, SOURCE, require_complete=True)
        assert type(refused.value) is expected
        selected.assert_called_once_with(params={"payment_intent": "pi_census", "limit": provider_poll.REFUND_PAGE_SIZE})
