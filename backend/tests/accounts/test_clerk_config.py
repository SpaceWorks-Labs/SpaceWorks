"""Clerk configuration: URL validation, the console API (write-only secret), and the switch's lockout guard."""

import pytest
from django.core.exceptions import ValidationError

from apps.accounts.clerk_config import clerk_origin
from apps.accounts.login_methods_services import parse_providers, update_login_methods
from apps.accounts.models import SocialIdentity, User
from apps.accounts.models_oidc import OidcProvider
from apps.audit.models import AuditLog
from tests.accounts.clerk_helpers import CLIENT_ID, FRONTEND_API, SECRET, clerk_row, switch_on

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("value", [
    "http://clerk.example.com", "https://clerk.example.com/path", "https://clerk.example.com?x=1",
    "https://user:pw@clerk.example.com", "https://clerk.example.com:8443", "https://10.0.0.5",
    "https://localhost", "https://clerk.internal", "https://clerk.local", "clerk.example.com", "",
    "https://clerk.example.com#frag"])
def test_frontend_api_url_must_be_a_public_https_origin(value):
    assert clerk_origin(value) is None
    row = OidcProvider(slug="c", display_name="Clerk", kind="clerk", hosted_project=value, client_id=CLIENT_ID)
    with pytest.raises(ValidationError):
        row.clean()
    row.save()
    assert row.issuer == "" and not row.is_configured  # fails closed


def test_valid_urls_normalize_and_client_id_is_required():
    assert clerk_origin("https://clerk.example.com/") == FRONTEND_API
    assert clerk_origin("https://dev-123.clerk.accounts.dev") == "https://dev-123.clerk.accounts.dev"
    with pytest.raises(ValidationError):
        OidcProvider(slug="c", display_name="Clerk", kind="clerk", hosted_project=FRONTEND_API, client_id=" ").clean()


def client_for_superadmin():
    from tests.r2_superadmin_local.helpers import api, superadmin

    return api(superadmin("clerk-root"))


def test_console_creates_a_clerk_provider_with_a_write_only_encrypted_secret():
    client = client_for_superadmin()
    created = client.post("/api/v1/admin/platform/oidc-providers", {
        "slug": "clerk", "display_name": "Clerk", "kind": "clerk", "hosted_project": FRONTEND_API + "/",
        "client_id": CLIENT_ID, "client_secret": SECRET}, format="json")
    assert created.status_code == 201, created.data
    assert created.data["issuer"] == FRONTEND_API and created.data["client_secret_set"] is True
    assert "client_secret" not in created.data and SECRET not in str(created.data)
    row = OidcProvider.objects.get(slug="clerk")
    assert row.client_secret != SECRET and row.get_client_secret() == SECRET
    # A blank secret on a later edit keeps the stored one; the clear flag removes it.
    assert client.patch(f"/api/v1/admin/platform/oidc-providers/{row.pk}", {"display_name": "Clerk SSO"},
                        format="json").status_code == 200
    row.refresh_from_db()
    assert row.get_client_secret() == SECRET
    client.patch(f"/api/v1/admin/platform/oidc-providers/{row.pk}", {"clear_client_secret": True}, format="json")
    row.refresh_from_db()
    assert row.client_secret == ""
    audit = AuditLog.objects.filter(action="platform.oidc_provider_saved").first()
    assert SECRET not in str(audit.meta)


def test_console_rejects_a_bad_frontend_api_url():
    response = client_for_superadmin().post("/api/v1/admin/platform/oidc-providers", {
        "slug": "clerk", "display_name": "Clerk", "kind": "clerk", "hosted_project": "http://clerk.example.com",
        "client_id": CLIENT_ID}, format="json")
    assert response.status_code == 400 and "hosted_project" in response.data


def test_install_choice_accepts_clerk_and_defaults_it_off():
    assert parse_providers("google,clerk") == {"google", "clerk"}
    with pytest.raises(ValidationError):
        parse_providers("google,clerks")
    row = update_login_methods({"google_enabled": True})
    assert row.clerk_enabled is False
    row = update_login_methods({"clerk_enabled": True})
    assert row.clerk_enabled is True


def test_switching_clerk_off_is_refused_when_it_is_someones_only_way_in():
    clerk_row()
    switch_on()
    person = User.objects.create_user(username="only-clerk", email="only@example.test")
    person.set_unusable_password()
    person.save()
    SocialIdentity.objects.create(user=person, provider="oidc:clerk", provider_sub="user_1")
    with pytest.raises(ValidationError):
        update_login_methods({"clerk_enabled": False})
    # Another surviving way in (a password) makes the same change safe.
    person.set_password("a-long-test-password-1")
    person.save()
    assert update_login_methods({"clerk_enabled": False}).clerk_enabled is False
