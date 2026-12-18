import hashlib
import hmac
from types import SimpleNamespace

import pytest

from apps.payments.providers.base import WebhookVerificationError
from apps.payments.providers.razorpay import RazorpayProvider


@pytest.mark.parametrize("payload", [b'[]', b'{"event":"payment.captured","payload":"unexpected"}',
                                     b'{"event":"payment.captured","payload":{"payment":{"entity":{"notes":["text"]}}}}'])
def test_signed_webhook_with_an_invalid_shape_is_rejected(payload):
    source = SimpleNamespace(webhook_secret="webhook-test-secret")
    signature = hmac.new(source.webhook_secret.encode(), payload, hashlib.sha256).hexdigest()

    with pytest.raises(WebhookVerificationError, match="unparseable body"):
        RazorpayProvider().verify_webhook(source, payload=payload, headers={"X-Razorpay-Signature": signature})
