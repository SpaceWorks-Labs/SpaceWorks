"""Malformed hosted identity-provider settings stay within the validation contract."""

from types import SimpleNamespace

import pytest

from apps.accounts.hosted_idp_config import assert_public_jwks_host, hosted_config_problem
from apps.accounts.login_methods_validation import available_providers
from apps.accounts.models_oidc import OidcProvider
from apps.accounts.social_jwt import SocialProviderUnavailable


@pytest.mark.parametrize("provider_list", [[{}], [["google"]], ["google", "google"]])
def test_invalid_upstream_provider_list_returns_a_configuration_problem(provider_list):
    row = OidcProvider(kind="supabase", hosted_project="https://project.supabase.co",
                       upstream_providers=provider_list)
    assert hosted_config_problem(row) == 'List one to eight supported upstream sign-in providers, for example ["google"].'


def test_bad_jwks_url_has_the_same_typed_refusal_as_an_unavailable_provider():
    with pytest.raises(SocialProviderUnavailable):
        assert_public_jwks_host("https://[")


@pytest.mark.django_db
def test_partial_clerk_repoint_persists_the_secret_clear():
    row = OidcProvider.objects.create(
        slug="partial-clerk-repoint", display_name="Clerk", kind="clerk",
        hosted_project="https://previous.example.com", client_id="client",
        client_secret="fernet:stored-credential",
    )

    row.hosted_project = "https://replacement.example.com"
    row.save(update_fields=["hosted_project"])
    row.refresh_from_db()

    assert (row.issuer, row.client_secret) == ("https://replacement.example.com", "")


def test_proposed_clerk_availability_uses_new_switch_value(monkeypatch):
    row = OidcProvider(kind="clerk", slug="clerk-browser", is_enabled=True,
                       issuer="https://login.example.test", jwks_url="https://login.example.test/keys",
                       client_id="browser")
    monkeypatch.setattr("apps.accounts.login_methods.clerk_login_enabled", lambda: False)
    monkeypatch.setattr("apps.accounts.hosted_idp_config.hosted_config_problem", lambda row: None)
    monkeypatch.setattr(OidcProvider.objects, "filter", lambda **kwargs: [row])
    social_settings = SimpleNamespace()
    proposed = SimpleNamespace(social_enabled=True, clerk_enabled=True)

    assert row.is_configured is False
    assert available_providers(proposed, social_settings=social_settings) == {"oidc:clerk-browser"}
