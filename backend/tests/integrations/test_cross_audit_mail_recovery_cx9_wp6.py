"""Ordinary skipped mail stays terminal; mandatory account proofs remain independent."""
import pytest

from apps.audit.models import AuditLog
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.dispatch_outbox import dispatch_email
from apps.integrations.models import EmailLog
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_email, pytest.mark.area_notifications]


@pytest.fixture
def mail_space(settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    space = make_space("wp6-mail-lifecycle")
    space.enabled_modules = [key for key in space.enabled_modules if key != "email"]
    space.save(update_fields=["enabled_modules"])
    monkeypatch.setattr("apps.integrations.email.makerspace_mail_connection", lambda *_, **_more: (None, "sender@example.test"))
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (None, "sender@example.test"))
    return space


def test_ordinary_disabled_mail_replay_is_terminal_but_fresh_restored_mail_sends(mail_space, mailoutbox):
    space = mail_space
    before = AuditLog.objects.count()
    values = dict(makerspace=space, to_email="recipient@example.test", subject="ورشة 🔧",
        text_body="Retained ordinary message", stream="account", event="optional_update", sync=True)
    skipped = dispatch_email(**values)
    assert (skipped.status, skipped.error, skipped.attempts) == (
        "skipped", "Email is disabled for this makerspace.", 0)
    retained = EmailLog.objects.filter(pk=skipped.pk).values().get()
    assert mailoutbox == []
    space.enabled_modules.append("email")
    space.save(update_fields=["enabled_modules"])
    _deliver(skipped)
    assert EmailLog.objects.filter(pk=skipped.pk).values().get() == retained
    assert mailoutbox == []
    fresh = dispatch_email(**values)
    fresh.refresh_from_db()
    assert (fresh.status, fresh.error, fresh.attempts) == ("sent", "", 1)
    assert len(mailoutbox) == 1
    assert (mailoutbox[0].to, mailoutbox[0].subject) == (["recipient@example.test"], "ورشة 🔧")
    _deliver(fresh)
    assert len(mailoutbox) == 1
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("event", ["password_reset", "email_verification", "security_login_code"])
def test_account_proof_is_sent_with_email_off_and_its_secret_is_never_persisted(mail_space, mailoutbox, event):
    secret = "wp6-one-time-proof-secret"
    row = dispatch_email(makerspace=mail_space, to_email="proof@example.test", subject="Account proof",
        text_body=secret, stream="account", event=event, persist_body=False, sync=True)
    row.refresh_from_db()
    assert (row.status, row.error, row.attempts, row.text_body, row.html_body) == ("sent", "", 1, "", "")
    assert len(mailoutbox) == 1
    assert mailoutbox[0].to == ["proof@example.test"]
    assert secret in mailoutbox[0].body
    assert secret not in str(EmailLog.objects.filter(pk=row.pk).values().get())
