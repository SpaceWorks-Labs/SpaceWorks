import hashlib
import hmac
import json
from unittest.mock import Mock

import pytest
from django.core.cache import cache

from apps.integrations import notification_wa_journal, notification_wa_meta_callbacks
from apps.integrations.models_endpoints import WhatsAppTemplate
from apps.integrations.notification_providers import ProviderResult
from tests.p2_wa_meta.test_provider import accepted_delivery, http  # noqa: F401

pytestmark = pytest.mark.django_db


def test_twice_sending_an_approved_template_lists_templates_once(
    wa, monkeypatch, accepted_delivery, django_capture_on_commit_callbacks,
):
    cache.clear()
    calls = http(monkeypatch)
    WhatsAppTemplate.objects.create(
        configuration=wa.config, event="accepted", audience="requester",
        feature="hardware_requests", template_name="loan_approved", locale="en",
        variables=["request.id"], needs_review=True,
    )
    row = accepted_delivery(wa.endpoint())

    with django_capture_on_commit_callbacks(execute=True):
        assert wa.provider.send(row, {}).accepted
    assert wa.provider.send(row, {}).accepted
    assert [method for method, _, _ in calls] == ["GET", "POST", "POST"]


def test_template_rejection_forces_one_refresh_and_retry(
    wa, monkeypatch, accepted_delivery, django_capture_on_commit_callbacks,
):
    cache.clear()
    calls = http(monkeypatch)
    WhatsAppTemplate.objects.create(
        configuration=wa.config, event="accepted", audience="requester",
        feature="hardware_requests", template_name="loan_approved", locale="en",
        variables=["request.id"], needs_review=True,
    )
    row = accepted_delivery(wa.endpoint())
    with django_capture_on_commit_callbacks(execute=True):
        assert wa.provider.send(row, {}).accepted

    refused = ProviderResult(False, error_code="template_required")
    send = Mock(return_value=refused)
    monkeypatch.setattr("apps.integrations.notification_wa_meta.send_message", send)

    assert wa.provider.send(row, {}) == refused
    assert [method for method, _, _ in calls] == ["GET", "POST", "GET"]
    assert send.call_count == 2


def test_authenticated_status_batch_verifies_once(wa, monkeypatch):
    rows = [{"id": f"wamid.batch-{index}", "status": "sent"} for index in range(50)]
    body = json.dumps(wa.payload("statuses", rows)).encode()
    signature = "sha256=" + hmac.new(wa.secrets["app_secret"].encode(), body, hashlib.sha256).hexdigest()
    verify = Mock(wraps=notification_wa_meta_callbacks.verified_payload)
    journal = Mock()
    monkeypatch.setattr(notification_wa_meta_callbacks, "verified_payload", verify)
    monkeypatch.setattr("apps.integrations.notification_wa_meta_views.verified_payload", verify)
    monkeypatch.setattr(notification_wa_journal, "accept_callback", journal)

    response = wa.post(None, raw=body, signature=signature)

    assert response.status_code == 200
    assert response.data == {"accepted": True}
    assert journal.call_count == len(rows)
    assert verify.call_count == 1


def test_non_ascii_digit_is_ignored_in_an_authenticated_status(wa, monkeypatch):
    journal = Mock()
    monkeypatch.setattr(notification_wa_journal, "accept_callback", journal)
    payload = wa.payload("statuses", [
        {"id": "wamid.bad-code", "status": "failed", "errors": [{"code": "\u00b2"}]},
        {"id": "wamid.valid-code", "status": "failed", "errors": [{"code": "131026"}]},
    ])

    response = wa.post(payload)

    assert response.status_code == 200
    assert response.data == {"accepted": True}
    assert [call.kwargs["extra"]["errors"] for call in journal.call_args_list] == [[], [{"code": 131026}]]
