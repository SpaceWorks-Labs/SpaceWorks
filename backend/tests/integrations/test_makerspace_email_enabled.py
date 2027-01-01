"""persona-fx-setup F4: "invitations by e-mail" means a mail account that can really send."""
from types import SimpleNamespace

import pytest

from apps.accounts.staff_invitation_delivery import _status_of
from apps.integrations import email
from apps.integrations.space_smtp_gate import smtp_fingerprint
from apps.makerspaces.models import Makerspace

SMTP = "django.core.mail.backends.smtp.EmailBackend"


@pytest.fixture
def platform(monkeypatch):
    state = SimpleNamespace(works=False, allowed=True)
    monkeypatch.setattr(email, "email_enabled", lambda: state.works)
    monkeypatch.setattr("apps.managed_hosting.platform_switch.platform_allowed", lambda space, channel: state.allowed)
    return state


def test_a_space_without_its_own_account_follows_the_platform(platform):
    space = Makerspace(pk=1)
    assert email.makerspace_email_enabled(space) is False
    platform.works = True
    assert email.makerspace_email_enabled(space) is True
    platform.allowed = False  # the space switched the platform sender off
    assert email.makerspace_email_enabled(space) is False


def test_an_own_smtp_account_counts_only_after_its_test(platform, settings):
    settings.EMAIL_BACKEND = SMTP
    space = Makerspace(pk=1, smtp_host="mail.example.org")
    assert email.makerspace_email_enabled(space) is False
    space.smtp_verified_fingerprint = smtp_fingerprint(space)
    assert email.makerspace_email_enabled(space) is True


def test_a_broken_provider_is_not_ready(platform, monkeypatch):
    platform.works = True

    def broken(space, tenant=False):
        raise ValueError("unreadable")
    monkeypatch.setattr("apps.integrations.mail_providers.selection.stored_config", broken)
    assert email.makerspace_email_enabled(Makerspace(pk=1, email_provider="resend")) is False


@pytest.mark.parametrize("status, error, shown", [
    ("sent", "", "sent"), ("pending", "", "pending"),
    ("failed", "email_delivery_failed:SMTPAuthenticationError", "unavailable"),
    ("skipped", "platform_email_disabled", "unavailable"),
    ("failed", "email_delivery_failed:SMTPRecipientsRefused", "failed"),
])
def test_a_mail_fault_is_not_blamed_on_the_address(status, error, shown):
    assert _status_of(SimpleNamespace(status=status, error=error)) == shown
