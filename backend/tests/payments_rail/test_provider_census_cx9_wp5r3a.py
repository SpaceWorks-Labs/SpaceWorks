"""Every registered provider x protocol operation has a fail-safe external boundary."""
import inspect
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.payments import stripe_client
from apps.payments.providers import PROVIDERS
from apps.payments.providers.base import (
    CheckoutRequest, PaymentProvider, PaymentsUnavailable, RefundRequest, WebhookVerificationError,
)
from apps.payments.resolution import PaymentSource

pytestmark = pytest.mark.area_payments
EXPECTED = {
    "create_checkout": "unavailable", "create_refund": "unavailable",
    "expire_checkout": "unconfirmed", "verify_webhook": "unverified",
}


def protocol_operations():
    return {name for name, method in vars(PaymentProvider).items()
            if not name.startswith("_") and inspect.isfunction(method)}


def provider_cases():
    for provider in sorted(PROVIDERS):
        for operation in sorted(protocol_operations()):
            yield pytest.param(provider, operation, id=provider + ":" + operation)


def test_every_provider_and_protocol_method_has_an_explicit_failure_contract():
    assert set(PROVIDERS) == {"stripe", "razorpay"}, "Bind new providers to a real external I/O fixture"
    assert protocol_operations() == set(EXPECTED), "A new provider method needs a failure/side-effect contract"
    assert {(provider, operation) for provider in PROVIDERS for operation in protocol_operations()} == {
        tuple(case.values) for case in provider_cases()
    }


@pytest.mark.parametrize("provider,operation", list(provider_cases()))
def test_each_provider_operation_fails_safe_at_its_real_external_boundary(provider, operation, monkeypatch):
    adapter = PROVIDERS[provider]
    source = PaymentSource("raw", "secret_cx9", "webhook_cx9", publishable_key="public_cx9", vendor=provider)
    sdk = Mock(side_effect=TimeoutError("CX9 provider read timeout"))
    http = Mock(side_effect=TimeoutError("CX9 provider read timeout"))
    signature = Mock(side_effect=ValueError("CX9 invalid signature"))
    monkeypatch.setattr(stripe_client, "build_client", sdk)
    monkeypatch.setattr(stripe_client, "_stripe_module", lambda: SimpleNamespace(
        Webhook=SimpleNamespace(construct_event=signature)))
    # Exercise Razorpay's HTTP exception translation, not a stubbed provider answer.
    monkeypatch.setattr("apps.payments.providers.razorpay.urllib.request.urlopen", http)
    if operation == "create_checkout":
        request = CheckoutRequest(amount_minor=1230, currency="kwd", description="تبرع 🔧",
            reference="cx9-1", success_url="https://space.example/paid", cancel_url="https://space.example/cancel",
            metadata={"payment_id": "1"}, idempotency_key="cx9-checkout-0")
        with pytest.raises(PaymentsUnavailable):
            adapter.create_checkout(source, request)
    elif operation == "create_refund":
        request = RefundRequest(payment_id="pay_cx9", amount_minor=1230, currency="kwd",
            reference="refund-cx9", idempotency_key="refund-cx9", metadata={"refund_id": "1"})
        with pytest.raises(PaymentsUnavailable):
            adapter.create_refund(source, request)
    elif operation == "expire_checkout":
        assert adapter.expire_checkout(source, "session_cx9") is False
    elif operation == "verify_webhook":
        with pytest.raises(WebhookVerificationError):
            adapter.verify_webhook(source, payload=b'{"id":"forged"}', headers={})
    else:
        pytest.fail("A discovered provider operation has no case: " + operation)
    counts = {
        "create_checkout": (1, 0, 0) if provider == "stripe" else (0, 1, 0),
        "create_refund": (1, 0, 0) if provider == "stripe" else (0, 1, 0),
        "expire_checkout": (2, 0, 0) if provider == "stripe" else (0, 2, 0),
        "verify_webhook": (0, 0, 1) if provider == "stripe" else (0, 0, 0),
    }
    assert (sdk.call_count, http.call_count, signature.call_count) == counts[operation]


@pytest.mark.parametrize("error_type", [TimeoutError, RuntimeError, PaymentsUnavailable])
def test_stripe_checkout_sdk_failure_preserves_typed_errors_and_hides_untyped_details(error_type, monkeypatch):
    source = PaymentSource("raw", "secret_cx9", "webhook_cx9", publishable_key="public_cx9", vendor="stripe")
    request = CheckoutRequest(amount_minor=1230, currency="kwd", description="تبرع 🔧",
        reference="cx9-1", success_url="https://space.example/paid", cancel_url="https://space.example/cancel",
        metadata={"payment_id": "1"}, idempotency_key="cx9-checkout-0")
    failure = error_type("CX9 provider error secret_cx9")
    create = Mock(side_effect=failure)
    build = Mock(return_value=SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(
        sessions=SimpleNamespace(create=create)))))
    monkeypatch.setattr(stripe_client, "build_client", build)
    with pytest.raises(PaymentsUnavailable) as caught:
        PROVIDERS["stripe"].create_checkout(source, request)
    assert build.call_args.args == (source,)
    assert build.call_count == 1
    assert create.call_count == 1
    assert create.call_args.kwargs["options"] == {"idempotency_key": request.idempotency_key}
    assert create.call_args.kwargs["params"]["line_items"][0]["price_data"]["unit_amount"] == 1230
    if error_type is PaymentsUnavailable:
        assert caught.value is failure
    else:
        assert type(caught.value) is PaymentsUnavailable
        assert caught.value.__cause__ is failure
        assert str(caught.value) == ""
