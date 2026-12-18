"""Host Google credential edits share the operator console's lockout guard."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_social import PlatformSocialAuthSettings, SocialIdentity
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db


def test_host_cannot_clear_the_only_provider_available_to_a_person():
    PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"social_enabled": True, "google_enabled": True})
    stored = PlatformSocialAuthSettings.objects.create(google_web_client_id="installation-client")
    user = User.objects.create_user(username="provider-only")
    SocialIdentity.objects.create(user=user, provider="google", provider_sub="test-identity")

    with pytest.raises(CommandError, match="lock out 1 account"):
        call_command("configure_social_auth", clear=True)

    stored.refresh_from_db()
    assert stored.google_web_client_id == "installation-client"
    assert not AuditLog.objects.filter(action="platform.social_auth_settings_updated").exists()


def test_host_google_credentials_audit_the_changed_fields_without_values():
    call_command("configure_social_auth", google_web_client_id="installation-client")
    call_command("configure_social_auth", google_web_client_id="installation-client")

    entry = AuditLog.objects.get(action="platform.social_auth_settings_updated")
    assert entry.meta == {"via": "command", "created": True, "changed_fields": ["google_web_client_id"]}
