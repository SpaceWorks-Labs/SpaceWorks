"""GAP-MEMBER2C (decisions 1169, 1174): the per-space Twilio and Meta callback URLs, accepted and refused.

A space with its OWN sender credentials takes a callback signed with its own secret on its own URL (Twilio status 200
`{"accepted": true}`, inbound 200 TwiML, Meta 200), and each leaves one durable receipt. The closed cases write nothing:

* a space with no sender of its own refuses every callback exactly 403;
* another space's URL refuses a callback signed with this space's secret exactly 403;
* a wrong secret is 403 on both providers.
"""
import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest
from django.http import QueryDict
from django.urls import reverse

from apps.integrations.messaging.webhook_signatures import twilio_signature
from apps.integrations.models_cutover import NotificationIngress
from apps.makerspaces.models import Makerspace
from tests.messaging.canonical_helpers import OWN_FROM, OWN_SID, OWN_SMS, sms_channel, whatsapp_channel
from tests.messaging.test_templates_m1h import own_meta

pytestmark = pytest.mark.django_db
BASE = "https://callbacks.example.test"
SECRET = OWN_SMS["auth_token"]


def _twilio(client, makerspace_id, kind, fields, *, secret=SECRET):
    path = reverse(f"messaging-twilio-{kind}", kwargs={"makerspace_id": makerspace_id})
    body = urlencode(fields)
    signature = twilio_signature(secret, BASE + path, QueryDict(body))
    return client.post(path, body, content_type="application/x-www-form-urlencoded", HTTP_X_TWILIO_SIGNATURE=signature)


def _meta(client, makerspace_id, document, *, secret="own-secret"):
    raw = json.dumps(document).encode()
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(reverse("messaging-meta", kwargs={"makerspace_id": makerspace_id}), raw,
                       content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signature)


def _status(sid="SMgm2c"):
    return {"AccountSid": OWN_SID, "From": OWN_FROM, "MessageSid": sid, "MessageStatus": "delivered"}


def _meta_document():
    return {"entry": [{"id": "456", "changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "321"}, "statuses": [{"id": "wamid.gm2c", "status": "sent"}]}}]}]}


def test_a_space_with_its_own_twilio_sender_takes_its_signed_status_and_inbound_callbacks(space, manager, member, client):
    sms_channel(space, manager, credentials=OWN_SMS)
    status = _twilio(client, space.pk, "status", _status())
    assert (status.status_code, status.json()) == (200, {"accepted": True})
    inbound = _twilio(client, space.pk, "inbound", {"AccountSid": OWN_SID, "To": OWN_FROM, "From": member.phone_e164,
                                                    "MessageSid": "SMin", "Body": "hello"})
    assert inbound.status_code == 200 and inbound["Content-Type"].startswith("text/xml")
    assert NotificationIngress.objects.filter(channel="sms").count() == 2


def test_the_twilio_callbacks_are_refused_without_a_sender_for_another_space_and_with_a_wrong_secret(space, manager, client):
    sms_channel(space, manager, credentials=OWN_SMS)
    other = Makerspace.objects.create(name="Other lab", slug="other-lab")
    assert _twilio(client, other.pk, "status", _status()).status_code == 403
    assert _twilio(client, other.pk, "inbound", {**_status(), "To": OWN_FROM}).status_code == 403
    assert _twilio(client, space.pk, "status", _status(), secret="wrong").status_code == 403
    assert not NotificationIngress.objects.exists()


def test_a_space_with_its_own_meta_sender_takes_its_signed_callback_and_refuses_a_wrong_secret(space, manager, client):
    whatsapp_channel(space, manager, credentials=own_meta("456") | {"app_secret": "own-secret"})
    other = Makerspace.objects.create(name="Other lab", slug="other-lab")
    assert _meta(client, space.pk, _meta_document(), secret="wrong").status_code == 403
    assert _meta(client, other.pk, _meta_document()).status_code == 403
    assert not NotificationIngress.objects.exists()
    assert _meta(client, space.pk, _meta_document()).status_code == 200
    assert NotificationIngress.objects.filter(channel="whatsapp").count() == 1
