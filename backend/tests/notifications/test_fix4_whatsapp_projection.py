"""R1-2: exact provider payloads cannot inherit private mail contexts."""
import json
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.integrations.models import NotificationPreference as TenantPreference
from apps.integrations.models_endpoints import WhatsAppTemplate
from apps.integrations.notification_wa_meta import MetaWhatsAppProvider
from apps.integrations.notification_wa_twilio import TwilioWhatsAppProvider
from tests.accounts.account_factories import make_staff
from tests.p2_wa_twilio.conftest import CONTENT, http, wa  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


@pytest.mark.parametrize("provider", ["twilio", "meta"])
@pytest.mark.parametrize("inside", [True, False])
@pytest.mark.parametrize("feature,event", [("events", "reimbursement.decision"), ("hardware_requests", "return_due_changed")])
@pytest.mark.parametrize("unsafe_binding", [False, True])
def test_session_and_featureless_template_payloads_are_reviewed(wa, monkeypatch, provider, inside, feature, event, unsafe_binding):
    w = wa
    w.space.enabled_modules = sorted(set(w.space.enabled_modules) | {"events", "event_reimbursements", "whatsapp"})
    w.space.save(update_fields=["enabled_modules"])
    TenantPreference.objects.update_or_create(makerspace=w.space, feature=feature, channel="whatsapp", defaults={"enabled": True})
    w.envelope.feature, w.envelope.event = feature, event
    w.envelope.context = {"makerspace.name": w.space.name, "approved_minor": 999999, "reason_code": "private-reason",
        "old_due_at": "old-private-date", "new_due_at": "new-private-date", "locale": "en"}
    w.envelope.save(update_fields=["feature", "event", "context"])
    w.endpoint.last_inbound_at = timezone.now() if inside else timezone.now() - timedelta(days=2)
    w.endpoint.save(update_fields=["last_inbound_at"])
    variables = ["approved_minor"] if unsafe_binding else ["makerspace.name"]
    binding = WhatsAppTemplate.objects.create(configuration=w.config, event=event, audience="requester", feature="",
        template_name=CONTENT if provider == "twilio" else "reviewed_notice", variables=variables, approved=True)
    payloads = []
    if provider == "twilio":
        adapter = TwilioWhatsAppProvider(w.config)
        def posted(request, timeout):
            from tests.p2_wa_twilio.conftest import FakeResponse, MESSAGE
            payloads.append(parse_qs(request.data.decode()))
            return FakeResponse(json.dumps({"sid": MESSAGE, "status": "queued"}).encode())
        monkeypatch.setattr("apps.integrations.notification_wa_twilio_http.request.build_opener",
            lambda *_: SimpleNamespace(open=posted))
    else:
        w.config.provider = w.endpoint.provider = w.delivery.provider = "meta"
        w.config.set_credentials({"app_id": "1", "business_account_id": "2", "phone_number_id": "3",
            "access_token": "meta-token", "app_secret": "meta-secret", "webhook_verify_token": "verify"})
        w.config.save(update_fields=["provider", "credentials"])
        w.endpoint.save(update_fields=["provider"])
        w.delivery.save(update_fields=["provider"])
        def graph_request(method, url, **kwargs):
            if method == "GET":
                return SimpleNamespace(status_code=200, headers={}, json=lambda: {"data": [{"name": "reviewed_notice",
                    "language": "en", "status": "APPROVED", "components": [{"type": "BODY", "text": "Update {{1}}"}]}]})
            payloads.append(kwargs["json"])
            return SimpleNamespace(status_code=200, headers={}, json=lambda: {"messages": [{"id": "wamid.77"}]})
        monkeypatch.setattr("apps.integrations.notification_wa_meta_http.requests.request", graph_request)
        adapter = MetaWhatsAppProvider(w.config)
    result = adapter.send(w.delivery, {"text": "MAIL: old-private-date new-private-date private-reason 999999"})
    if not inside and unsafe_binding:
        assert (result.accepted, result.error_code, payloads) == (False, "template_required", [])
        return
    assert (result.accepted, result.error_code, len(payloads)) == (True, "", 1)
    body = w.space.name + (": a reimbursement record needs your attention. Sign in to review it." if feature == "events"
        else ": a loan or booking record has an update. Sign in to review it.")
    if provider == "twilio":
        assert payloads[0]["To"] == ["whatsapp:" + w.endpoint.destination]
        if inside:
            assert payloads[0]["Body"] == [body]
            assert "ContentVariables" not in payloads[0]
        else:
            assert payloads[0]["ContentSid"] == [CONTENT]
            assert json.loads(payloads[0]["ContentVariables"][0]) == {"1": w.space.name}
            assert "Body" not in payloads[0]
    else:
        from apps.integrations.notification_wa_meta_reference import client_reference
        expected = {"type": "text", "text": {"body": body, "preview_url": False}} if inside else {
            "type": "template", "template": {"name": "reviewed_notice", "language": {"code": "en"},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": w.space.name}]}]}}
        # The reference is a timestamped signature, so it differs between two calls a second apart:
        # compare the payload without it and prove the reference names this delivery and attempt.
        assert len(payloads) == 1
        reference = payloads[0].pop("biz_opaque_callback_data")
        assert payloads == [{"messaging_product": "whatsapp", "recipient_type": "individual",
            "to": w.endpoint.destination[1:], **expected}]
        from apps.integrations.notification_wa_meta_reference import referenced_delivery
        assert referenced_delivery(w.config, reference) == referenced_delivery(
            w.config, client_reference(w.config, w.delivery)) == (w.delivery.pk, w.delivery.attempt_count)
    assert all(value not in json.dumps(payloads) for value in ("approved_minor", "999999", "private-reason", "old-private-date", "new-private-date"))


@pytest.mark.parametrize("feature", [None, "events"])
def test_unsafe_template_write_is_exact_400_even_without_feature(wa, feature):
    user = make_staff(wa.space, username="projection-template-manager")
    client = APIClient()
    client.force_authenticate(user)
    body = {"event": "reimbursement.decision", "audience": "requester", "locale": "en",
        "template_name": CONTENT, "variables": ["approved_minor", "reason_code"]}
    if feature:
        body["feature"] = feature
    response = client.patch(f"/api/v1/integrations/makerspace/{wa.space.pk}/channels/whatsapp",
        {"templates": [body]}, format="json")
    assert response.status_code == 400, response.data
    assert response.data["templates"][0]["variables"][0].code == "unreviewed_projection"
    assert WhatsAppTemplate.objects.count() == 0
