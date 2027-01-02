"""screens-08-r2 F9 without a database: only a provider that can confirm this person now is offered."""
from types import SimpleNamespace

import pytest

from apps.accounts.models_social import PlatformSocialAuthSettings
from apps.accounts.reauthentication_methods import usable_providers

pytestmark = pytest.mark.area_auth


@pytest.mark.parametrize(("factor", "enabled", "expected"), [
    (None, True, ["google", "oidc:campus"]), ("totp", True, ["github", "google", "oidc:campus"]), ("totp", False, []),
], ids=["no second factor", "second factor", "social sign-in off"])
def test_only_providers_that_can_confirm_are_offered(monkeypatch, factor, enabled, expected):
    linked = ["apple", "github", "google", "oidc:campus", "oidc:gone"]
    identities = SimpleNamespace(order_by=lambda _: SimpleNamespace(values_list=lambda *_, **__: linked))
    settings = SimpleNamespace(filter=lambda **_: SimpleNamespace(first=lambda: None))
    monkeypatch.setattr(PlatformSocialAuthSettings, "objects", settings)
    monkeypatch.setattr("apps.accounts.login_methods.social_login_enabled", lambda: enabled)
    monkeypatch.setattr("apps.accounts.reauthentication_factors.second_factor", lambda user: factor)
    monkeypatch.setattr("apps.accounts.social_lockout.provider_configured", lambda settings, key: key != "apple")
    monkeypatch.setattr("apps.accounts.models_oidc.redirect_provider_for_slug",
                        lambda slug: object() if slug == "campus" else None)
    assert usable_providers(SimpleNamespace(social_identities=identities)) == expected
