"""A failed private proof gets a new nonce only after proven nonacceptance."""
from datetime import timedelta
import smtplib
import pytest
from django.core.mail import get_connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts
from apps.accounts.models import SecurityAlert
from apps.accounts.security_alert_delivery import deliver, recover
from apps.integrations.models import EmailLog
from apps.audit.models import AuditLog
from tests.accounts.login_risk_helpers import person

pytestmark = pytest.mark.django_db


def test_definite_failure_can_recover_and_unknown_acceptance_is_held(settings, monkeypatch, django_capture_on_commit_callbacks):
    from django.core import mail
    from apps.integrations.mail_providers import delivery
    settings.PII_ENCRYPTION_ENABLED = False
    connection = get_connection("django.core.mail.backends.locmem.EmailBackend")
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (connection, "platform@example.test"))
    original = delivery.send
    monkeypatch.setattr(delivery, "send", lambda *args: (_ for _ in ()).throw(
        smtplib.SMTPRecipientsRefused({"owner@example.test": (450, b"retry")})))
    user = person("recover-security")
    with django_capture_on_commit_callbacks(execute=True):
        row = security_alerts.new_device(user, network_label="private network", ua_label="private browser")
    row.refresh_from_db()
    assert row.delivery_state == "retry"
    assert row.delivery_attempts == 1
    assert row.ua_label == "private browser"
    old_digest = row.nonce_digest
    monkeypatch.setattr(delivery, "send", original)
    SecurityAlert.objects.filter(pk=row.pk).update(delivery_retry_at=timezone.now() - timedelta(seconds=1))
    recover()
    recover()
    row.refresh_from_db()
    assert (row.delivery_state, row.delivery_attempts, row.ua_label, row.network_label) == ("sent", 2, None, None)
    assert row.nonce_digest != old_digest
    assert EmailLog.objects.filter(recipient=user, status="sent").count() == 1
    assert AuditLog.objects.filter(action="auth.security_alert_sent", target_id=str(user.pk)).count() == 1
    token = mail.outbox[-1].body.split("#token=", 1)[1].split()[0]
    # Marking used exercises the token endpoint's uniform refusal without changing credentials.
    SecurityAlert.objects.filter(pk=row.pk).update(used_at=timezone.now())
    refused = APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token}, format="json")
    assert refused.status_code == 400
    assert refused.data["code"] == "security_alert_used"
    monkeypatch.setattr(delivery, "send", lambda *args: (_ for _ in ()).throw(TimeoutError("unknown")))
    with django_capture_on_commit_callbacks(execute=True):
        unknown = security_alerts.password_changed(user)
    unknown.refresh_from_db()
    assert unknown.delivery_state == "held"
    before = EmailLog.objects.filter(recipient=user).count()
    assert deliver(unknown.pk) is False
    recover()
    assert EmailLog.objects.filter(recipient=user).count() == before
    assert "private browser" not in str(list(AuditLog.objects.values_list("meta", flat=True)))


def test_broker_failure_falls_back_and_repeated_claim_cannot_send_twice(settings, monkeypatch, django_capture_on_commit_callbacks):
    settings.PII_ENCRYPTION_ENABLED = False
    connection = get_connection("django.core.mail.backends.locmem.EmailBackend")
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (connection, "platform@example.test"))
    monkeypatch.setattr("apps.accounts.tasks_security_alerts.deliver_security_alert_task.delay",
        lambda *args: (_ for _ in ()).throw(ConnectionError("broker unavailable")))
    user = person("broker-security")
    with django_capture_on_commit_callbacks(execute=True):
        row = security_alerts.password_changed(user)
    assert deliver(row.pk) is False
    recover()
    assert EmailLog.objects.filter(recipient=user, status="sent").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_claim_does_not_duplicate_inflight_mail(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from types import SimpleNamespace
    from django.db import connections
    started, release = Event(), Event()
    calls = []
    user = person("concurrent-security")
    row = SecurityAlert.objects.create(user=user, kind="new_device", nonce_digest="p" * 64,
        sent_at=timezone.now(), expires_at=timezone.now() + timedelta(days=1))

    def transport(**values):
        calls.append(values["recipient_id"])
        started.set()
        assert release.wait(10)
        return SimpleNamespace(status="sent")

    def first():
        try:
            return deliver(row.pk)
        finally:
            connections.close_all()

    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", transport)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(first)
        try:
            assert started.wait(10)
            assert deliver(row.pk) is False
        finally:
            release.set()
        assert future.result(timeout=10) is True
    assert calls == [user.pk]
    row.refresh_from_db()
    assert (row.delivery_state, row.delivery_attempts) == ("sent", 1)
