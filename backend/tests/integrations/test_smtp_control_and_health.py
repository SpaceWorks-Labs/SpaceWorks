"""/control/ keeps the SMTP password rule; unencrypted and stuck mail are not reported as healthy (B13-r2 F6)."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.apiclients.admin_forms import ApiClientAdminForm
from apps.integrations.email_provider_forms import PlatformEmailProviderForm
from apps.integrations.models_email import PlatformEmailSettings

SAVED = SimpleNamespace(smtp_host="mail.example.com", smtp_password="ciphertext", smtp_use_tls=True,
                        smtp_use_ssl=False)
CHANGES = [{"smtp_host": "other.example.com"}, {"smtp_use_tls": False}]


@pytest.mark.parametrize("changes", CHANGES)
def test_the_api_client_form_asks_for_the_saved_password_again(changes):
    errors = []
    form = SimpleNamespace(add_error=lambda field, message: errors.append(field))
    ApiClientAdminForm._require_smtp_password(form, changes, SAVED)
    assert errors == ["smtp_password"]
    errors.clear()
    ApiClientAdminForm._require_smtp_password(form, {**changes, "smtp_password": "typed"}, SAVED)
    assert errors == []


@pytest.mark.parametrize("changes", CHANGES)
def test_the_platform_email_form_refuses_and_points_to_the_web_console(changes):
    form = PlatformEmailProviderForm.__new__(PlatformEmailProviderForm)
    form.instance = PlatformEmailSettings(smtp_host="mail.example.com", smtp_password="ciphertext",
                                          smtp_use_tls=True)
    form.cleaned_data = dict(changes)
    with pytest.raises(Exception, match="web console") as refused:
        PlatformEmailProviderForm.clean(form)
    assert isinstance(refused.value, ValidationError)


@pytest.mark.django_db
def test_an_unencrypted_own_server_warns_and_a_long_deferred_message_counts_as_stalled():
    from apps.integrations.health_status import _email_section, _smtp_section
    from apps.integrations.models import EmailLog
    from tests.return_helpers import make_space

    space = make_space("b13r2-health")
    space.smtp_host = "mail.example.com"
    space.smtp_use_tls = space.smtp_use_ssl = False
    space.save()
    section = _smtp_section(space)
    assert section["status"] == "warn" and section["encrypted"] is False
    for hours in (1, 72):
        log = EmailLog.objects.create(makerspace=space, stream="hardware", to_email="a@example.com",
                                      subject="s", status=EmailLog.Status.PENDING, error="deferred:email:x")
        EmailLog.objects.filter(pk=log.pk).update(created_at=timezone.now() - timedelta(hours=hours),
                                                  updated_at=timezone.now() - timedelta(hours=hours))
    assert _email_section(space)["stalled"] == 1
