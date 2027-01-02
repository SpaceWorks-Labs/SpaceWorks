"""Platform and tenant SMS/WhatsApp callback mounts, using real provider signatures."""
import base64
import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest
from django.http import QueryDict
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.messaging.protections import recipient_hash
from apps.integrations.messaging.webhook_signatures import twilio_signature
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.models_cutover import NotificationCutover, NotificationIngress
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from tests.messaging.canonical_helpers import (envelope, OWN_FROM, OWN_SID, PLATFORM_FROM, PLATFORM_SMS_KEY,
    PLATFORM_WA_KEY, SID, platform_sms, platform_whatsapp, sms_channel, whatsapp_channel)
from tests.return_helpers import make_member, make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications, pytest.mark.area_sms,
              pytest.mark.area_whatsapp, pytest.mark.area_webhook]
CASES = {
    "apps.integrations.views_messaging_webhooks.TwilioMessagingWebhookView:POST": (
        "messaging-twilio-platform-status", "messaging-twilio-status",
        "messaging-twilio-platform-inbound", "messaging-twilio-inbound"),
    "apps.integrations.views_messaging_webhooks.MetaMessagingWebhookView:POST": (
        "messaging-meta-platform", "messaging-meta"),
}
BASE = "https://callbacks.example.test"


@pytest.fixture(autouse=True)
def callbacks_only(activated_notification_deployment):
    NotificationCutover.objects.filter(pk=1).update(sending_enabled=False)


@pytest.fixture
def messaging_world():
    with override_settings(MESSAGING_WEBHOOK_BASE_URL=BASE,
                           API_CLIENT_ENC_KEY=base64.urlsafe_b64encode(b"d" * 32).decode()), seed_context(transactional=True):
        # Replay facts into canonical rows while leaving sending disabled.
        NotificationCutover.objects.update_or_create(pk=1, defaults={"route": "canonical", "sending_enabled": False})
        space = make_space("census-d02-messaging")
        person = make_member("census-d02-recipient", space, membership_role="member", role="requester")
        person.phone_e164 = "+14155552671"
        person.save(update_fields=["phone_e164"])
        platform_sms()
        platform_whatsapp()
        sms = sms_channel(space, credentials={"account_sid": OWN_SID, "from_number": OWN_FROM, "auth_token": "c" * 32})
        meta = whatsapp_channel(space, credentials={"app_id": "111", "app_secret": "own-secret",
            "business_account_id": "654", "phone_number_id": "321", "access_token": "own-access",
            "webhook_verify_token": "own-verify"})
        yield space, person, sms, meta


def delivery(world, channel, scope):
    space, person, sms, meta = world
    config = sms if channel == "sms" else meta
    sender = (PLATFORM_SMS_KEY if channel == "sms" else PLATFORM_WA_KEY) if scope == "platform" else config.sender_key
    message_id = "SMcensusD02" if channel == "sms" else "wamid.census.d02"
    intent = envelope(space, person, key=channel + scope, source_kind="migration.history")
    return NotificationDelivery.objects.create(makerspace=space, envelope=intent, channel=channel,
        target_key=channel, provider="twilio" if channel == "sms" else "meta", state="accepted",
        sender_key=sender, provider_id=message_id, recipient_phone_hash=recipient_hash("phone", person.phone_e164))


def twilio(world, scope, kind):
    space, person, _, _ = world
    prefix = "messaging-twilio-platform-" if scope == "platform" else "messaging-twilio-"
    url = reverse(prefix + kind, kwargs={} if scope == "platform" else {"makerspace_id": space.pk})
    sid, number, secret = (SID, PLATFORM_FROM, "twilio-secret") if scope == "platform" else (OWN_SID, OWN_FROM, "c" * 32)
    fields = {"AccountSid": sid, "From": number, "To": person.phone_e164,
              "MessageSid": "SMcensusD02", "MessageStatus": "delivered", "NumSegments": "2"}
    if kind == "inbound":
        fields.update(From=person.phone_e164, To=number, Body="STOP")
    raw = urlencode(fields)
    signature = twilio_signature(secret, BASE + url, QueryDict(raw))
    return lambda: APIClient().post(url, raw, content_type="application/x-www-form-urlencoded",
                                   HTTP_X_TWILIO_SIGNATURE=signature)


def meta(world, scope):
    space = world[0]
    url = reverse("messaging-meta-platform" if scope == "platform" else "messaging-meta",
                  kwargs={} if scope == "platform" else {"makerspace_id": space.pk})
    business, phone, secret = ("456", "123", "meta-secret") if scope == "platform" else ("654", "321", "own-secret")
    raw = json.dumps({"entry": [{"id": business, "changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": phone}, "statuses": [{"id": "wamid.census.d02", "status": "delivered"}]}}]}]}).encode()
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return lambda: APIClient().post(url, raw, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signature)


@pytest.mark.parametrize("scope", ["platform", "tenant"])
@pytest.mark.parametrize("channel", ["sms", "whatsapp"])
def test_status_redelivery_preserves_one_delivery_observation_and_receipt(messaging_world, channel, scope):
    row = delivery(messaging_world, channel, scope)
    send = twilio(messaging_world, scope, "status") if channel == "sms" else meta(messaging_world, scope)
    receipts, audits = NotificationIngress.objects.count(), AuditLog.objects.count()
    first = send()
    assert (first.status_code, first.data) == (200, {"accepted": True})
    row.refresh_from_db()
    assert row.state == "delivered"
    assert NotificationIngress.objects.count() == receipts + 1
    assert NotificationIngress.objects.get(provider=row.provider).state == "processed"
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "notification.webhook_received", "notification.delivery_observed"]
    if channel == "sms":
        assert row.billed_segments == 2
    before = effects()
    replay = send()
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


@pytest.mark.parametrize("scope", ["platform", "tenant"])
def test_stop_redelivery_never_duplicates_protection_or_reconsents(messaging_world, scope):
    from apps.integrations.models_messaging_consent import MessagingSuppression

    send = twilio(messaging_world, scope, "inbound")
    receipts = NotificationIngress.objects.count()
    suppressions = MessagingSuppression.objects.count()
    first = send()
    assert first.status_code == 200
    assert first.content == b'<?xml version="1.0" encoding="UTF-8"?><Response/>'
    assert NotificationIngress.objects.count() == receipts + 1
    assert MessagingSuppression.objects.count() == suppressions + 1
    assert NotificationIngress.objects.get().state == "processed"
    before = effects()
    replay = send()
    assert (replay.status_code, replay.content) == (200, first.content)
    unchanged(before)
