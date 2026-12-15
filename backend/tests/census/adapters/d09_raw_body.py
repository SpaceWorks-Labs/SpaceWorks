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
from urllib.parse import urlencode

from cryptography.fernet import Fernet
from django.db import transaction
from django.test import override_settings
from rest_framework.test import APIClient
from tests.census.assertions_census_D07 import rollback_block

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
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name = view_name(operation)
    path = re.sub(r"<(?:\w+:)?public_code>", world.space.public_code, operation.path)
    send = lambda body, headers: APIClient().post(  # noqa: E731
        path, body, content_type="application/json", HTTP_HOST="localhost", **headers)
    with override_settings(API_CLIENT_ENC_KEY=Fernet.generate_key().decode(),
                           PLATFORM_DOMAIN_SUFFIX=".managed.test"), rollback_block():
        with boundary_tenant_write(world.space.pk):
            body, header = configure(name, world.space)
        accepted, refused = send(body, header(SECRET)), send(body, header(OTHER))
        transaction.set_rollback(True)
    assert accepted.status_code == 200, (operation.key, "a correctly signed body", accepted.status_code)
    assert refused.status_code == 400, (operation.key, "a body signed with another secret", refused.status_code)
    one = {"path": path, "validated": True, "raw_body": True, "valid": accepted.status_code,
           "invalid": refused.status_code}
    return {"browser": one, "native": one}


def messaging_outcomes(operation, world):
    # 1290 sweep: use the mounted provider routes and the canonical sender verification;
    # backend/apps/integrations/views_messaging_webhooks.py:57,66,79,118,127,135
    from django.urls import resolve, reverse
    from apps.integrations.messaging.senders import reserve_sender
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name = operation.name.rsplit(":", 1)[-1]
    platform = "-platform" in name
    space = None if platform else world.space
    scope = {"owner": "platform" if platform else "makerspace", "makerspace": space}
    path = reverse(operation.name, kwargs={} if platform else {"makerspace_id": space.pk})
    assert resolve(path).func is operation.callback
    base = "https://callbacks.example.test"
    client = APIClient()
    with override_settings(API_CLIENT_ENC_KEY=Fernet.generate_key().decode(),
                           MESSAGING_WEBHOOK_BASE_URL=base), rollback_block():
        if view_name(operation) == "TwilioMessagingWebhookView":
            sid = "AC" + "d" * 32
            number, peer = "+14155551234", "+14155554321"
            with boundary_tenant_write(world.space.pk):
                reserve_sender(sender_key=f"twilio:{sid}:{number}", channel="sms", webhook_secret=SECRET, **scope)
            twilio_inputs(client, path, base, name.endswith("-inbound"), sid, number, peer)
        else:
            assert view_name(operation) == "MetaMessagingWebhookView"
            with boundary_tenant_write(world.space.pk):
                reserve_sender(sender_key="meta:416:613", channel="whatsapp", webhook_secret=SECRET, **scope)
            meta_inputs(client, path)
        transaction.set_rollback(True)
    outcome = {"path": path, "validated": True, "valid": 200, "invalid": 400, "unauthenticated": 403}
    return {"browser": outcome, "native": outcome}


def twilio_inputs(client, path, base, inbound, sid, number, peer):
    from django.http import QueryDict
    from apps.integrations.messaging.webhook_signatures import twilio_signature

    def send(fields, secret=SECRET):
        raw = urlencode(fields)
        return client.post(path, raw, content_type="application/x-www-form-urlencoded",
                           HTTP_X_TWILIO_SIGNATURE=twilio_signature(secret, base + path, QueryDict(raw)))

    fields = {"AccountSid": sid, "From": peer if inbound else number, "To": number if inbound else peer}
    body = {**fields, "MessageSid": "SMcensusD09", **({"Body": "Hello"} if inbound else {"MessageStatus": "delivered"})}
    invalid = send(fields)
    assert (invalid.status_code, invalid.json()) == (400, {"detail": "Invalid callback fields."})
    unauthenticated = send(body, OTHER)
    assert (unauthenticated.status_code, unauthenticated.json()) == (403, {"detail": "Invalid callback signature or sender."})
    accepted = send(body)
    if inbound:
        assert (accepted.status_code, accepted.content) == (200, b'<?xml version="1.0" encoding="UTF-8"?><Response/>')
    else:
        assert (accepted.status_code, accepted.json()) == (200, {"accepted": True})


def meta_inputs(client, path):
    def send(raw, secret=SECRET):
        signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return client.post(path, raw, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signature)

    body = b'{"entry":[{"id":"416","changes":[{"field":"messages","value":{"metadata":{"phone_number_id":"613"},"messages":[]}}]}]}'
    invalid = send(b'{"entry":')
    assert (invalid.status_code, invalid.json()) == (400, {"detail": "Invalid JSON body."})
    unauthenticated = send(body, OTHER)
    assert (unauthenticated.status_code, unauthenticated.json()) == (403, {"detail": "Invalid callback signature."})
    accepted = send(body)
    assert (accepted.status_code, accepted.json()) == (200, {"accepted": True})
