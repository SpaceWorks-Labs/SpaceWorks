"""Round 2 F8: every alert that carries the "This wasn't me" link says that it unlinks."""

from types import SimpleNamespace

import pytest
from django.template.loader import render_to_string
from django.utils import timezone


@pytest.mark.parametrize("kind", ["new_device", "password_changed", "mfa_changed", "lockout", "email_changed"])
@pytest.mark.parametrize("suffix", ["txt", "html"])
def test_the_mail_mentions_unlinking(kind, suffix):
    context = {"user": SimpleNamespace(display_name="A", username="a"), "link": "https://x.test/l",
               "expires_days": 14, "alert": SimpleNamespace(sent_at=timezone.now(), network_label="", ua_label="")}

    body = " ".join(render_to_string(f"email/security_{kind}.{suffix}", context).split())

    assert "unlinks your phone number and sign-in providers" in body
