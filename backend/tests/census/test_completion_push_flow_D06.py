"""Pinned adapter pushes and browser alerts retain exact failed-attempt state."""
import logging
import socket
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from tests.census.completion_http_faults_D06 import pinned_connection
from tests.census.faults_census_D06 import assert_sanitized, urllib_fault
from tests.census.adapters.serializer_factory_D06 import World

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications, pytest.mark.area_devices]


class PushAvailabilityDiagnosticFailure(AssertionError):
    pass


def test_adapter_push_retains_command_and_retry_state(monkeypatch, caplog):
    from apps.devices import services_adapter_webhook as push
    from apps.devices.models import AdapterBinding, AdapterCommand, AdapterWebhook, AdapterWebhookDelivery
    from tests.parity_0120.adapter_api.adapter_case import adapter_case
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))])
    monkeypatch.setattr("apps.devices.tasks.deliver_adapter_webhook_task.delay", lambda *a, **kw: None)
    case = adapter_case("census-d06-push")
    response = case["client"].put(reverse("devices:admin-adapter-webhook", args=[case["device"].pk]),
        {"url": "https://hooks.example.com/census"}, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None)
    response = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
        {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert (response.status_code, response.data.get("code")) == (201, None)
    row = AdapterWebhookDelivery.objects.get(makerspace=case["space"])
    models = (AdapterCommand, AdapterBinding, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    connection = pinned_connection(monkeypatch, "timeout")
    caplog.set_level(logging.INFO)
    assert push.deliver(row.pk) == "failed"
    connection.request.assert_called_once()
    row.refresh_from_db()
    hook = AdapterWebhook.objects.get(device=case["device"])
    assert (row.status, row.attempts, row.last_error, row.last_status_code, row.delivered_at) == (
        "pending", 1, "delivery_failed", None, None)
    assert row.next_attempt_at > timezone.now()
    assert (hook.enabled, hook.consecutive_failures, hook.last_success_at) == (True, 1, None)
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    assert_sanitized(caplog.records)
    logs = [(r.__dict__.get("delivery_id"), r.__dict__.get("error_code")) for r in caplog.records
            if r.name == push.__name__]
    if logs != [(row.pk, "delivery_failed")]:
        raise PushAvailabilityDiagnosticFailure(f"Expected one adapter diagnostic, got {logs!r}")


def test_browser_alert_failure_preserves_inbox_and_subscription(settings, monkeypatch, caplog):
    from cryptography.hazmat.primitives.asymmetric import ec
    from apps.accounts.models import User
    from apps.notifications import browser_alert_crypto as crypto, browser_alerts
    from apps.notifications.models_browser_alerts import BrowserAlertSubscription
    from apps.notifications.models_inbox import NotificationInboxRow
    ctx = World.seed()
    settings.WEB_PUSH_VAPID_PRIVATE_KEY = crypto.b64u((1).to_bytes(32, "big"))
    settings.WEB_PUSH_VAPID_SUBJECT = "mailto:census@example.test"
    ctx.space.enabled_features = sorted(set(ctx.space.enabled_features) | {"notifications.web_push"})
    ctx.space.save(update_fields=["enabled_features"])
    browser_key = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(*crypto.POINT)
    row = BrowserAlertSubscription(makerspace=ctx.space, user=ctx.actor,
        p256dh=crypto.b64u(browser_key), endpoint_sha256="a" * 64)
    row.set_secrets("https://fcm.googleapis.com/fcm/send/census", crypto.b64u(b"x" * 16))
    row.save()
    inbox = NotificationInboxRow.objects.create(makerspace=ctx.space, user=ctx.actor, feature="hardware_requests",
        event="accepted", event_key=uuid4(), title="Loan", summary="Loan changed", audience="staff")
    models = (User, NotificationInboxRow, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    subscription = BrowserAlertSubscription.objects.filter(pk=row.pk).values().get()
    selected, _reply = urllib_fault(monkeypatch, browser_alerts.urllib.request, "timeout")
    caplog.set_level(logging.WARNING)
    assert browser_alerts.deliver_browser_alert(inbox.pk) == 0
    selected.assert_called_once()
    row.refresh_from_db()
    assert (row.failures, row.last_sent_at, row.revoked_at) == (1, None, None)
    after = BrowserAlertSubscription.objects.filter(pk=row.pk).values().get()
    assert {k: v for k, v in after.items() if k != "failures"} == {
        k: v for k, v in subscription.items() if k != "failures"}
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    logs = [r for r in caplog.records if r.name == browser_alerts.__name__
            and r.__dict__.get("error_code") == "browser_alert_unavailable"]
    if len(logs) != 1:
        raise PushAvailabilityDiagnosticFailure("Expected one sanitized browser alert diagnostic")
