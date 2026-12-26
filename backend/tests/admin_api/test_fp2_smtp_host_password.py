import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import PlatformEmailSettings
from tests.accounts.reauth_helpers import session_token
from tests.return_helpers import authenticated_client, make_member, make_space, make_user

pytestmark = pytest.mark.django_db

OLD_HOST = "old-mail.example.test"
NEW_HOST = "new-mail.example.test"
OLD_PASSWORD = "existing-mail-secret"
NEW_PASSWORD = "replacement-mail-secret"


@pytest.fixture(params=["platform", "tenant"])
def email_settings(request, monkeypatch):
    monkeypatch.setattr("apps.integrations.smtp_validation.socket.getaddrinfo",
                        lambda host, port, type=None: [(None, None, None, None, ("8.8.8.8", port))])
    if request.param == "platform":
        user = make_user("fp2-smtp-root", role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
        row = PlatformEmailSettings.load()
        url = reverse("admin-platform-email-settings")
        action = "platform.email_settings_updated"
    else:
        row = make_space("fp2-smtp-space")
        user = make_member("fp2-smtp-manager", row)
        url = reverse("admin-api-settings", kwargs={"makerspace_id": row.pk})
        action = "api_integration.updated"
    row.smtp_host = OLD_HOST
    row.smtp_port = 587
    row.set_smtp_password(OLD_PASSWORD)
    row.save(update_fields=["smtp_host", "smtp_port", "smtp_password"])
    return authenticated_client(user), url, row, action


def test_host_change_requires_a_password_and_does_not_write_or_audit(email_settings):
    client, url, row, action = email_settings
    response = client.patch(url, {"smtp_host": NEW_HOST}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "smtp_password_required")
    assert response.data["smtp_password"] == ["Enter the password again when you change the mail server."]
    row.refresh_from_db()
    assert (row.smtp_host, row.get_smtp_password()) == (OLD_HOST, OLD_PASSWORD)
    assert not AuditLog.objects.filter(action=action).exists()


@pytest.mark.parametrize("password", [NEW_PASSWORD, ""])
def test_host_change_allows_replacement_or_explicit_clear_and_audits_only_field_names(email_settings, password):
    client, url, row, action = email_settings
    response = client.patch(url, {"smtp_host": NEW_HOST, "smtp_password": password}, format="json")
    assert response.status_code == 200
    assert response.data["smtp_password_set"] is bool(password)
    assert "smtp_password" not in response.data
    row.refresh_from_db()
    assert (row.smtp_host, row.get_smtp_password()) == (NEW_HOST, password)
    assert AuditLog.objects.get(action=action).meta == {"fields": ["smtp_host", "smtp_password"]}


@pytest.mark.parametrize("change", [
    {"smtp_port": 2525}, {"smtp_username": "other"}, {"smtp_use_tls": False, "smtp_use_ssl": True},
])
def test_port_user_name_or_encryption_change_needs_the_password_too(email_settings, change):
    client, url, row, _ = email_settings
    response = client.patch(url, change, format="json")
    assert (response.status_code, response.data["code"]) == (400, "smtp_password_required")
    response = client.patch(url, {**change, "smtp_password": NEW_PASSWORD}, format="json")
    assert response.status_code == 200
    row.refresh_from_db()
    assert row.get_smtp_password() == NEW_PASSWORD


def test_platform_email_reads_work_without_step_up_but_writes_require_it(settings):
    origin = "http://localhost:5000"
    settings.PLATFORM_STAFF_ORIGINS = [origin]
    user = make_user("fp2-smtp-unverified-root", role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
    client = APIClient(HTTP_ORIGIN=origin)
    client.force_authenticate(user=user, token=session_token(user))
    url = reverse("admin-platform-email-settings")

    assert client.get(url).status_code == 200
    response = client.patch(url, {"smtp_port": 2525}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")
    assert not AuditLog.objects.filter(action="platform.email_settings_updated").exists()


def test_clearing_the_host_removes_the_saved_password_only_when_asked(email_settings):
    """A saved secret belongs to its server (backend-B13-r3 F1): it is neither kept nor cleared unasked."""
    client, url, row, _ = email_settings
    response = client.patch(url, {"smtp_host": ""}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "smtp_password_required")
    row.refresh_from_db()
    assert (row.smtp_host, row.get_smtp_password()) == (OLD_HOST, OLD_PASSWORD)
    response = client.patch(url, {"smtp_host": "", "smtp_password": ""}, format="json")
    assert response.status_code == 200
    assert response.data["smtp_password_set"] is False
    row.refresh_from_db()
    assert (row.smtp_host, row.get_smtp_password()) == ("", "")
