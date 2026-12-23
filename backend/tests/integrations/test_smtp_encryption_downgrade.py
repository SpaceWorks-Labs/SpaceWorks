"""A stored SMTP password is never silently moved to an unencrypted connection (B13 suspicion). Database-free."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations.smtp_validation import require_password_for_smtp_host_change

STORED = SimpleNamespace(smtp_host="mail.example.org", smtp_password="sealed", smtp_use_tls=True,
                         smtp_use_ssl=False)


def test_turning_encryption_off_asks_for_the_password_again():
    with pytest.raises(ValidationError) as refused:
        require_password_for_smtp_host_change({"smtp_use_tls": False}, STORED)
    assert "smtp_password" in refused.value.detail


@pytest.mark.parametrize("attrs", [
    {"smtp_use_tls": False, "smtp_password": "typed"}, {"smtp_use_tls": False, "smtp_use_ssl": True},
    {"smtp_host": "mail.example.org"},
])
def test_an_encrypted_change_or_a_retyped_password_is_accepted(attrs):
    require_password_for_smtp_host_change(attrs, STORED)
