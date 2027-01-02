"""605(f): exact first/cooldown/escalation and out-of-band quota receipts."""
from datetime import timedelta
import pytest
from django.utils import timezone
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models_email import EmailLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.operation_failure_policy import observe, sweep, quota_warning
from apps.integrations.operation_failure_notifications import prepare
from tests.return_helpers import make_space
from tests.accounts.account_factories import make_staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def world(slug):
    space = make_space(slug)
    manager = make_staff(space, username=slug + "-manager", email=slug + "@example.test", email_verified_at=timezone.now())
    User.objects.create_superuser(username=slug + "-root", email=slug + "-root@example.test",
        role="superadmin", email_verified_at=timezone.now())
    return space, manager


def test_first_failure_six_hour_cooldown_and_scheduled_escalation(monkeypatch):
    space, manager = world("failure-cooldown")
    start = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: start)
    from types import SimpleNamespace
    monkeypatch.setattr("apps.audit.services.datetime", SimpleNamespace(now=lambda _: timezone.now()))
    first = observe(space=space, integration="sms", kind="delivery")
    observe(space=space, integration="sms", kind="delivery")
    assert AuditLog.objects.filter(action="operations.failure_opened").count() == 1
    assert AuditLog.objects.filter(action="operations.failure_alerted").count() == 1
    assert list(EmailLog.objects.filter(source_kind="operations.attention").values_list("recipient_id", flat=True)) == [manager.pk]
    assert list(NotificationEnvelope.objects.filter(source_kind="operations.attention").values_list("recipient_id", flat=True)) == [manager.pk]
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(hours=6) - timedelta(microseconds=1))
    observe(space=space, integration="sms", kind="delivery")
    assert AuditLog.objects.filter(action="operations.failure_alerted").count() == 1
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(hours=6))
    observe(space=space, integration="sms", kind="delivery")
    assert AuditLog.objects.filter(action="operations.failure_alerted").count() == 2
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(hours=24))
    sweep(); sweep()
    escalation = AuditLog.objects.get(action="operations.failure_alerted", meta__escalation=True)
    assert escalation.meta["incident_id"] == first.pk
    root = User.objects.get(username="failure-cooldown-root")
    assert list(EmailLog.objects.filter(source_id=escalation.pk, source_kind="operations.attention").values_list("recipient_id", flat=True)) == [root.pk]
    observe(space=space, integration="sms", kind="delivery", recovered=True)
    sweep()
    assert AuditLog.objects.filter(action="operations.failure_alerted", meta__escalation=True).count() == 1


def test_quota_80_100_once_per_period_and_key_even_without_inbox_or_tenant_email():
    space, manager = world("quota-warning")
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"email", "notifications"}]
    space.save(update_fields=["enabled_modules"])
    for used in (79, 80, 80, 99, 100, 100):
        quota_warning(space, "sms", "2026-11", used, 100)
    assert list(AuditLog.objects.filter(action="operations.quota_warning").order_by("pk").values_list("meta__threshold", flat=True)) == [80, 100]
    logs = EmailLog.objects.filter(source_kind="operations.attention")
    assert list(logs.values_list("recipient_id", "makerspace_id")) == [(manager.pk, None), (manager.pk, None)]
    assert all(prepare(log) is True for log in logs)
    assert NotificationEnvelope.objects.filter(source_kind="operations.attention").count() == 0
    quota_warning(space, "sms", "2026-12", 80, 100)
    quota_warning(space, "whatsapp", "2026-11", 80, 100)
    assert logs.all().count() == 4


def test_alert_mail_failure_is_nonrecursive_and_unknown_delivery_is_not_resent(monkeypatch):
    from types import SimpleNamespace
    from apps.integrations.operation_failure_hooks import email, delivery
    calls = []
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.safely", lambda **kw: calls.append(kw))
    email(SimpleNamespace(source_kind="operations.attention", status="failed"))
    delivery(SimpleNamespace(historical=False, envelope=SimpleNamespace(source_kind="ordinary"), channel="sms", state="held"))
    assert calls == []


def test_recovery_invalidates_old_notice_and_terminal_history_does_not_reopen():
    from apps.integrations.operation_failure_hooks import email
    space, _ = world("failure-recovered")
    original = EmailLog.objects.create(makerspace=space, stream="events", event="published",
        to_email="owner@example.test", status="failed", attempts=1)
    email(original)
    alert = EmailLog.objects.get(source_kind="operations.attention")
    assert prepare(alert) is True
    original.status = "sent"
    original.save(update_fields=["status"])
    email(original)
    assert prepare(alert) is False
    original.status = "failed"
    email(original)
    assert AuditLog.objects.filter(action="operations.failure_opened").count() == 1
    assert AuditLog.objects.filter(action="operations.failure_alerted").count() == 1


def test_failed_platform_security_mail_alerts_only_current_operators():
    from apps.integrations.operation_failure_hooks import email
    _, manager = world("platform-security-failure")
    original = EmailLog.objects.create(makerspace=None, stream="account", event="security_password_changed",
        source_kind="accounts.security_alert", to_email="private@example.test", status="failed", attempts=1,
        connection_kind="platform")
    email(original)
    alert = EmailLog.objects.get(source_kind="operations.attention")
    root = User.objects.get(username="platform-security-failure-root")
    assert (alert.recipient_id, alert.event) == (root.pk, "delivery_attention_required")
    assert alert.recipient_id != manager.pk
    assert prepare(alert) is True


def test_out_of_band_mail_keeps_tenant_suppression():
    from apps.integrations.email_preferences import address_hash
    from apps.integrations.models_suppression import EmailSuppression
    space, manager = world("attention-suppressed")
    observe(space=space, integration="sms", kind="delivery")
    alert = EmailLog.objects.get(source_kind="operations.attention")
    EmailSuppression.objects.create(makerspace=space, address_hash=address_hash(space.pk, manager.email), reason="bounce")
    assert prepare(alert) is False


@pytest.mark.parametrize("value", [
    {"cooldown_seconds": True}, {"cooldown_seconds": 3599}, {"cooldown_seconds": 86401},
    {"escalation_seconds": 86399}, {"escalation_seconds": 604801},
    {"templates": {"security_password_changed": {"body": "Custom security wording"}}},
    {"templates": {"backup_failed": {"body": "{credentials}"}}},
    {"templates": {"backup_failed": {"body": "{makerspace_name.__class__}"}}},
    {"templates": {"backup_failed": {"subject": "Subject\nInjected header"}}},
])
def test_operational_editor_refuses_hostile_wording_security_and_unbounded_timing(value):
    from apps.admin_api.views_platform import PlatformEmailSettingsSerializer
    from apps.integrations.models_email import PlatformEmailSettings
    serializer = PlatformEmailSettingsSerializer(PlatformEmailSettings.load(), data={"operational_notices": value}, partial=True)
    assert serializer.is_valid() is False
    assert serializer.errors["operational_notices"][0].code == "invalid"


def test_platform_template_and_timing_customisation_stays_operational():
    from apps.integrations.models_email import PlatformEmailSettings
    from apps.integrations.operational_notice_settings import render, timing
    from apps.integrations.operation_failure_policy import SOURCE
    world("operational-editor")
    policy = PlatformEmailSettings.load()
    policy.operational_notices = {"cooldown_seconds": 7200, "escalation_seconds": 172800,
        "templates": {"backup_failed": {"subject": "Backup needs review", "body": "Open the platform operations page."}}}
    policy.full_clean(); policy.save(update_fields=["operational_notices"])
    assert timing() == (timedelta(hours=2), timedelta(hours=48))
    incident = observe(integration="deployment_backup", kind="backup", event="backup_failed")
    receipt = AuditLog.objects.get(action="operations.failure_alerted", meta__incident_id=incident.pk)
    assert render(receipt, "backup_failed") == {"subject": "Backup needs review", "text": "Open the platform operations page."}
    alert = EmailLog.objects.get(source_kind=SOURCE)
    assert prepare(alert) is True
    assert alert._rendered_email.text_body == "Open the platform operations page."
