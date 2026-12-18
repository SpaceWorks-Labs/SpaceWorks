import hashlib
import hmac
import json
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from django.http import QueryDict
from django.urls import reverse

from apps.accounts import turnstile
from apps.integrations.messaging.webhook_signatures import twilio_signature
from apps.integrations.models_cutover import NotificationIngress
from apps.operations.cloud_jobs.tick_views import empty_tick_body
from tests.messaging.test_webhooks_m1h_b import BASE, meta_document, pipeline  # noqa: F401


@pytest.mark.django_db
def test_signed_twilio_status_accepts_charset(client, pipeline):
    path = reverse("messaging-twilio-platform-status")
    body = urlencode({"AccountSid": pipeline.sms.account_sid, "From": pipeline.sms.from_number,
                      "To": pipeline.member.phone_e164, "MessageSid": "SMtest", "MessageStatus": "delivered"})
    signature = twilio_signature("twilio-secret", BASE + path, QueryDict(body))

    response = client.post(path, body, content_type="application/x-www-form-urlencoded; charset=UTF-8",
                           HTTP_X_TWILIO_SIGNATURE=signature)

    assert response.status_code == 200
    assert response.json() == {"accepted": True}
    assert NotificationIngress.objects.count() == 1


@pytest.mark.django_db
def test_signed_meta_status_accepts_charset(client, pipeline):
    raw = json.dumps(meta_document(statuses=[{"id": "wamid.test", "status": "delivered"}])).encode()
    signature = "sha256=" + hmac.new(b"meta-secret", raw, hashlib.sha256).hexdigest()

    response = client.post(reverse("messaging-meta-platform"), raw,
                           content_type="application/json; charset=utf-8", HTTP_X_HUB_SIGNATURE_256=signature)

    assert response.status_code == 200
    assert response.json() == {"accepted": True}
    assert NotificationIngress.objects.count() == 1


def test_turnstile_form_token_survives_media_type_parameters():
    request = SimpleNamespace(headers={}, content_type="multipart/form-data; boundary=test",
                              POST={turnstile.TOKEN_FIELD: "sample-token"})
    assert turnstile.token(request) == "sample-token"


def test_tick_empty_json_accepts_media_type_parameters_but_no_fields():
    request = SimpleNamespace(META={"CONTENT_LENGTH": "2"}, body=b"{}", content_type="Application/JSON; charset=utf-8")
    assert empty_tick_body(request) is True
    request.body = b'{"key": 1}'
    request.META["CONTENT_LENGTH"] = str(len(request.body))
    assert empty_tick_body(request) is False
