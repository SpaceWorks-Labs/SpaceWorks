import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import PlatformEmailSettings
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db


def test_switching_platform_email_to_environment_clears_and_audits_the_saved_password():
    root = make_user("fp2-email-root", role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
    row = PlatformEmailSettings.load()
    row.email_provider = "smtp"
    row.smtp_host = "smtp.example.test"
    row.set_smtp_password("stored-test-password")
    row.save(update_fields=["email_provider", "smtp_host", "smtp_password"])

    client, url = authenticated_client(root), reverse("admin-platform-email-settings")
    unsaid = client.patch(url, {"email_provider": "", "smtp_host": ""}, format="json")
    assert (unsaid.status_code, unsaid.data["code"]) == (400, "smtp_password_required")
    response = client.patch(url, {"email_provider": "", "smtp_host": "", "smtp_password": ""}, format="json")

    assert response.status_code == 200
    assert (response.data["email_provider"], response.data["smtp_host"], response.data["smtp_password_set"]) == ("", "", False)
    assert "smtp_password" not in response.data
    row.refresh_from_db()
    assert (row.email_provider, row.smtp_host, row.smtp_password) == ("", "", "")
    assert AuditLog.objects.get(action="platform.email_settings_updated").meta == {
        "fields": ["email_provider", "smtp_host", "smtp_password"],
    }
