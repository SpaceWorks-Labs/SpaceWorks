"""D09 raw-body adapters: signed provider webhooks whose handler authenticates ``request.body``.

The three payment webhooks decode nothing through a serializer (their OpenAPI request is None, the
raw-body schema is added at the contracts regen). Their input IS the signed byte string, so the adapter
builds it exactly as the provider does (Stripe: ``t=<ts>,v1=HMAC-SHA256(secret, "<ts>." + body)``;
Razorpay: ``HMAC-SHA256(secret, body)`` hex, as the settlement tests sign) with the space's or platform's
configured webhook secret. The valid body must be acknowledged 200; the same body signed with another
secret must be refused with the generic 400, never a 5xx, and nothing persists (rolled back).
"""
import hashlib
import hmac
import json
import re
import time

from cryptography.fernet import Fernet
from django.db import transaction
from django.test import override_settings
from rest_framework.test import APIClient

RAW_BODY_VIEWS = frozenset({"StripeWebhookView", "RazorpayWebhookView", "StripeConnectWebhookView"})
SECRET, OTHER = "whsec_census_signing_secret", "whsec_census_someone_else"
STRIPE_BODY = json.dumps({"id": "evt_census", "object": "event", "type": "census.ignored",
                          "data": {"object": {}}}).encode()
RAZORPAY_BODY = json.dumps({"event": "census.ignored", "payload": {}}).encode()


def view_name(operation):
    return getattr(getattr(operation.callback, "cls", None), "__name__", "")


def is_raw_body(operation):
    return view_name(operation) in RAW_BODY_VIEWS and operation.method == "POST"


def stripe_header(secret, body=STRIPE_BODY):
    stamp = int(time.time())
    digest = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return {"HTTP_STRIPE_SIGNATURE": f"t={stamp},v1={digest}"}


def razorpay_header(secret, body=RAZORPAY_BODY):
    return {"HTTP_X_RAZORPAY_SIGNATURE": hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(),
            "HTTP_X_RAZORPAY_EVENT_ID": "evt_census"}


def configure(name, space):
    """Store the webhook secret the way the settings API does; returns (body, header builder)."""
    from apps.payments.models import MakerspacePaymentSettings, PlatformStripeConnectSettings
    if name == "StripeConnectWebhookView":
        platform = PlatformStripeConnectSettings.load()
        platform.set_stripe_webhook_secret(SECRET)
        platform.save()
        return STRIPE_BODY, stripe_header
    row = MakerspacePaymentSettings.for_makerspace(space)
    if name == "StripeWebhookView":
        row.set_stripe_secret_key("sk_test_census")
        row.set_stripe_webhook_secret(SECRET)
        row.save()
        return STRIPE_BODY, stripe_header
    row.razorpay_key_id = "rzp_test_census"
    row.set_razorpay_key_secret("census-razorpay-secret")
    row.set_razorpay_webhook_secret(SECRET)
    row.save()
    return RAZORPAY_BODY, razorpay_header


def raw_body_outcomes(operation, world):
    name = view_name(operation)
    path = re.sub(r"<(?:\w+:)?public_code>", world.space.public_code, operation.path)
    send = lambda body, headers: APIClient().post(  # noqa: E731
        path, body, content_type="application/json", HTTP_HOST="localhost", **headers)
    with override_settings(API_CLIENT_ENC_KEY=Fernet.generate_key().decode(),
                           PLATFORM_DOMAIN_SUFFIX=".managed.test"), transaction.atomic():
        body, header = configure(name, world.space)
        accepted, refused = send(body, header(SECRET)), send(body, header(OTHER))
        transaction.set_rollback(True)
    assert accepted.status_code == 200, (operation.key, "a correctly signed body", accepted.status_code)
    assert refused.status_code == 400, (operation.key, "a body signed with another secret", refused.status_code)
    one = {"path": path, "validated": True, "raw_body": True, "valid": accepted.status_code,
           "invalid": refused.status_code}
    return {"browser": one, "native": one}
