"""A saved mail secret stays with the server and provider it was typed for (B13-r3 F1). Database-free."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations.smtp_validation import require_password_for_smtp_host_change

STORED = SimpleNamespace(smtp_host="mail.example.org", smtp_password="sealed", smtp_use_tls=True,
                         smtp_use_ssl=False, smtp_port=587, smtp_username="mailer", email_provider="smtp",
                         email_provider_config="")
RESEND = SimpleNamespace(smtp_host="", smtp_password="", email_provider="resend", email_provider_config="sealed")


@pytest.mark.parametrize("attrs", [
    {"smtp_host": "other.example.org"}, {"smtp_host": ""}, {"smtp_port": 25}, {"smtp_username": "else"},
    {"smtp_use_tls": False}, {"smtp_use_tls": False, "smtp_use_ssl": True}, {"email_provider": "inherit"},
])
def test_a_change_of_server_or_provider_needs_the_password_in_the_same_write(attrs):
    with pytest.raises(ValidationError) as refused:
        require_password_for_smtp_host_change(attrs, STORED)
    assert "smtp_password" in refused.value.detail
    # Typed again, or sent empty to remove it: both are said out loud.
    require_password_for_smtp_host_change({**attrs, "smtp_password": "typed"}, STORED)
    require_password_for_smtp_host_change({**attrs, "smtp_password": ""}, STORED)


@pytest.mark.parametrize("target", ["", "inherit", "smtp", "brevo"])
def test_a_provider_change_never_clears_saved_credentials_unasked(target):
    with pytest.raises(ValidationError) as refused:
        require_password_for_smtp_host_change({"email_provider": target}, RESEND)
    assert "email_provider_config" in refused.value.detail
    require_password_for_smtp_host_change({"email_provider": target, "email_provider_config": {}}, RESEND)


def test_a_save_that_changes_nothing_about_the_server_asks_for_nothing():
    require_password_for_smtp_host_change({
        "smtp_host": "mail.example.org", "smtp_port": 587, "smtp_username": "mailer", "smtp_use_tls": True,
        "smtp_use_ssl": False, "email_provider": "smtp", "smtp_from_email": "a@example.org"}, STORED)
    # The older empty provider with a host is SMTP already.
    legacy = SimpleNamespace(**{**vars(STORED), "email_provider": ""})
    require_password_for_smtp_host_change({"email_provider": "smtp"}, legacy)
