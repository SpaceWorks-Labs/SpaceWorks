"""Recovery never rolls back a credential mutation or replays an ambiguous send."""
from datetime import timedelta
import smtplib
import time

import pytest
from django.core import mail
from django.core.mail import get_connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts
from apps.accounts.models import User, SecurityAlert
from apps.accounts.security_alert_delivery import deliver, recover
from apps.integrations.models import EmailLog
from tests.accounts.login_risk_helpers import PASSWORD, ORIGIN, person

# Free provider reservations must commit before transport, as in the real worker.
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(params=["full", "free"])
def transport(settings, monkeypatch, request):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = request.param
    settings.PII_ENCRYPTION_ENABLED = False
    settings.PASSWORD_BREACH_CHECK_ENABLED = False
    connection = get_connection("django.core.mail.backends.locmem.EmailBackend")
    from apps.integrations.mail_providers.config import validate_config
    from apps.integrations.mail_providers.budget_config import credential_fingerprint
    connection.spaceworks_mail_config = validate_config("resend", {"api_key": "test-security-provider"},
                                                       "platform@example.test")
    settings.FREE_EMAIL_ACCOUNT_KEY = "security-fixture"
    settings.FREE_EMAIL_ACCOUNTS = {"security-fixture": {
        "provider": "resend", "daily_cap": 100, "monthly_cap": 1000,
        "credential_fingerprints": [credential_fingerprint(connection.spaceworks_mail_config)],
        "reset_timezone": "UTC"}}
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (connection, "platform@example.test"))
    monkeypatch.setattr("apps.accounts.tasks_security_alerts.deliver_security_alert_task.delay",
                        lambda *a: (_ for _ in ()).throw(ConnectionError("broker down")))
    return connection


def reject(*args):
    raise smtplib.SMTPRecipientsRefused({"owner@example.test": (450, b"retry")})


def test_password_commits_under_failure_and_recovered_link_works_once(transport, monkeypatch, django_capture_on_commit_callbacks):
    from apps.integrations.mail_providers import delivery
    original = delivery.send
    monkeypatch.setattr(delivery, "send", reject)
    user = person("password-delivery-completion")
    client = APIClient()
    client.force_authenticate(user)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/api/v1/auth/change-password", {
            "current_password": PASSWORD, "new_password": "Changed password 02923!"}, format="json")
    assert response.status_code == 200, response.data
    user.refresh_from_db()
    assert user.check_password("Changed password 02923!") is True
    row = SecurityAlert.objects.get(user=user, kind="password_changed")
    assert row.delivery_state == "retry"
    monkeypatch.setattr(delivery, "send", original)
    SecurityAlert.objects.filter(pk=row.pk).update(delivery_retry_at=timezone.now() - timedelta(seconds=1))
    recover()
    recover()
    assert EmailLog.objects.filter(recipient=user, source_kind="accounts.security_alert", status="sent").count() == 1
    token = mail.outbox[-1].body.split("#token=", 1)[1].split()[0]
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **kw: None)
    used = APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token}, format="json", HTTP_ORIGIN=ORIGIN)
    assert used.status_code == 200
    assert used.data["signed_out"] is True
    again = APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token}, format="json", HTTP_ORIGIN=ORIGIN)
    assert (again.status_code, again.data["code"]) == (400, "security_alert_used")


@pytest.mark.parametrize("outcome,expected", [("sent", "sent"), ("failed", "held")])
def test_stale_claim_reconciliation_uses_its_attempt_log_without_resending(transport, monkeypatch, outcome, expected):
    from uuid import uuid4
    user = person("stale-security-" + outcome)
    attempt = uuid4()
    row = SecurityAlert.objects.create(user=user, kind="mfa_changed", nonce_digest="a" * 64,
        expires_at=timezone.now() + timedelta(days=1), delivery_state="sending", attempt_id=attempt,
        delivery_attempts=1, delivery_retry_at=timezone.now() - timedelta(seconds=1))
    from apps.integrations.dispatch_outbox import _create_email_log
    _create_email_log(makerspace=None, recipient_id=user.pk, to_email="", subject="", text_body="", html_body="",
        stream="account", event="security_mfa_changed", audience="user", connection_kind="platform",
        source_kind="accounts.security_alert", source_id=str(row.pk), source_metadata={"attempt_id": str(attempt)},
        status=outcome)
    calls = []
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: calls.append(kw))
    recover()
    recover()
    row.refresh_from_db()
    assert (row.delivery_state, row.delivery_attempts) == (expected, 1)
    assert calls == []


def test_expired_recovered_link_is_uniformly_refused(transport, django_capture_on_commit_callbacks):
    user = person("expired-recovered-security")
    with django_capture_on_commit_callbacks(execute=True):
        row = security_alerts.password_changed(user)
    token = mail.outbox[-1].body.split("#token=", 1)[1].split()[0]
    SecurityAlert.objects.filter(pk=row.pk).update(sent_at=timezone.now() - timedelta(days=2),
        expires_at=timezone.now() - timedelta(seconds=1))
    response = APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "security_alert_used")


def test_security_email_suppression_does_not_reverse_the_authority_change(transport, django_capture_on_commit_callbacks):
    from apps.integrations.email_preferences import address_hash
    from apps.integrations.models_suppression import EmailSuppression
    user = person("suppressed-security")
    EmailSuppression.objects.create(makerspace=None, address_hash=address_hash(None, user.email), reason="bounce")
    with django_capture_on_commit_callbacks(execute=True):
        user.access_status = "restricted"
        user.save(update_fields=["access_status"])
    from apps.integrations.mail_providers.outbox import drain
    drain(monotonic_deadline=time.monotonic() + 30)
    log = EmailLog.objects.get(source_kind="accounts.authority_change", recipient=user)
    assert (log.status, log.error) == ("skipped", "email_address_suppressed")
    user.refresh_from_db()
    assert user.access_status == "restricted"


def test_recovery_change_commits_when_its_mandatory_alert_fails(transport, monkeypatch, django_capture_on_commit_callbacks):
    from apps.integrations.mail_providers import delivery
    from apps.accounts.models_mfa import UserMFA
    from tests.accounts.mfa_helpers import enrolled
    monkeypatch.setattr(delivery, "send", reject)
    user = person("mfa-delivery-completion")
    enrolled(user)
    client = APIClient()
    client.force_authenticate(user)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/api/v1/auth/mfa/recovery", {"password": PASSWORD}, format="json")
    assert response.status_code == 200, response.data
    assert len(response.data["recovery_codes"]) == 10
    assert len(UserMFA.objects.get(user=user).recovery_digests) == 10
    assert list(SecurityAlert.objects.filter(user=user, kind="mfa_changed").values_list("delivery_state", flat=True)) == ["retry"]
