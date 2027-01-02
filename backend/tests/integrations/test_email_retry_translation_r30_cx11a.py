"""Retry refusals translate at call time and retain their original restrictions."""
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone, translation

from apps.audit.models import AuditLog
from apps.integrations import services
from apps.integrations.models import EmailLog
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_email]
CASES = [
    ("deferred", "failed", "Stored content", "Delivery is deferred or requires acceptance reconciliation."),
    ("sending", "sending", "Stored content", "This email is still sending; only stalled sends can be retried."),
    ("sent", "sent", "Stored content", "Only failed or stalled emails can be retried."),
    ("content", "failed", "", "This email cannot be retried (no stored content)."),
]


@pytest.mark.parametrize("case,status,body,message", CASES)
def test_each_retry_refusal_uses_the_active_runtime_locale_without_changing_the_log(
        case, status, body, message, settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    log = EmailLog.objects.create(to_email="retry-r30@example.org", subject="Retry",
        text_body=body, status=status,
        email_retry_at=timezone.now() + timedelta(hours=1) if case == "deferred" else None)
    before = EmailLog.objects.filter(pk=log.pk).values().get(), list(AuditLog.objects.order_by("pk").values())
    calls = []

    def translated(value):
        calls.append((translation.get_language(), value))
        return "[" + translation.get_language() + "] " + value

    monkeypatch.setattr(services, "gettext", translated)
    for locale in ("fr", "es"):
        with translation.override(locale), no_writes(), pytest.raises(services.EmailRetryError) as caught:
            services.retry_email_log(None, log)
        assert str(caught.value) == "[" + locale + "] " + message
        assert (EmailLog.objects.filter(pk=log.pk).values().get(),
                list(AuditLog.objects.order_by("pk").values())) == before
    assert calls == [("fr", message), ("es", message)]
    catalogue = (Path(__file__).resolve().parents[2] / "locale/en/LC_MESSAGES/django.po").read_text(encoding="utf-8")
    assert 'msgid "' + message + '"\nmsgstr ""' in catalogue
