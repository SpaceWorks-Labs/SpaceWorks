"""Every configured provider records the selected credential owner on its connection."""
from types import SimpleNamespace

import pytest

from apps.integrations import email
from apps.integrations.mail_providers import connections, selection
from apps.integrations.mail_providers.config import BACKENDS, MailConfig
from apps.integrations.models import PlatformEmailSettings
from apps.makerspaces.models import Makerspace

pytestmark = [pytest.mark.area_events, pytest.mark.area_email]


@pytest.mark.parametrize("provider", sorted(BACKENDS))
@pytest.mark.parametrize("origin", ["own", "platform_db", "platform_environment"])
def test_connection_captures_credential_owner_for_every_provider(provider, origin, monkeypatch, settings):
    own = Makerspace(email_provider=provider, smtp_host="smtp.example.org", smtp_from_email="own@example.org")
    platform = PlatformEmailSettings(email_provider=provider, smtp_host="smtp.example.org", from_email="platform@example.org")
    instance = own if origin == "own" else platform if origin == "platform_db" else None
    config = MailConfig(provider, "sender@example.org", {"api_key": "selected-key", "server_token": "selected-token",
                        "domain": "example.org", "region": "eu"})
    built, validations = [], []

    def build(backend, **kwargs):
        built.append((backend, kwargs))
        return SimpleNamespace()

    settings.EMAIL_HOST = "env.example.org"
    monkeypatch.setattr(connections, "get_connection", build)
    monkeypatch.setattr(connections, "validate_smtp_endpoint", lambda *args: validations.append(args))
    transport, sender = connections.connection_for(config, instance)
    expected = "own" if origin == "own" else "platform"
    assert (transport.provider_source, transport.spaceworks_mail_config, sender) == (expected, config, config.sender)
    assert len(built) == 1 and built[0][0] == BACKENDS[provider]
    kwargs = built[0][1]
    if provider == "smtp":
        host = "env.example.org" if instance is None else "smtp.example.org"
        assert kwargs["host"] == host and validations == [(host, kwargs["port"])]
    elif provider == "ses":
        assert kwargs["mail_config"] is config and validations == []
    else:
        key = "server_token" if provider == "postmark" else "api_key"
        assert kwargs[key] == config.credentials[key] and validations == []
    # The selected owner is stable when its mutable configuration changes.
    own.email_provider, platform.email_provider = "inherit", ""
    assert transport.provider_source == expected and transport.spaceworks_mail_config is config


@pytest.mark.parametrize("branch", ["own", "inherit", "missing", "unverified_smtp", "platform_environment"])
def test_http_selector_fallback_keeps_platform_owner_instead_of_tenant_settings(branch, monkeypatch):
    own = Makerspace(email_provider="resend", smtp_from_email="own@example.org")
    platform = PlatformEmailSettings(email_provider="resend", from_email="platform@example.org")
    own_config = MailConfig("resend", "own@example.org", {"api_key": "own-key"})
    platform_config = MailConfig("resend", "platform@example.org", {"api_key": "platform-key"})
    if branch == "inherit":
        own.email_provider = "inherit"
    elif branch == "missing":
        own.email_provider = ""
    elif branch == "unverified_smtp":
        own.email_provider, own.smtp_host = "smtp", "smtp.example.org"
    elif branch == "platform_environment":
        own.email_provider, platform.email_provider = "inherit", ""
    from apps.integrations import space_smtp_gate
    from apps.managed_hosting import platform_switch
    monkeypatch.setattr(space_smtp_gate, "smtp_verified", lambda space: False)
    monkeypatch.setattr(platform_switch, "platform_allowed", lambda *args: True)
    monkeypatch.setattr(PlatformEmailSettings, "load", lambda: platform)
    monkeypatch.setattr(selection, "stored_config", lambda instance, **kwargs:
                        own_config if instance is own and branch == "own" else
                        platform_config if instance is platform else None)
    monkeypatch.setattr(selection, "environment_config", lambda: platform_config)
    monkeypatch.setattr(connections, "get_connection", lambda *args, **kwargs: SimpleNamespace())
    transport, sender = email.makerspace_mail_connection(own)
    expected = own_config if branch == "own" else platform_config
    assert transport.spaceworks_mail_config is expected and sender == expected.sender
    assert transport.provider_source == ("own" if branch == "own" else "platform")
    own.email_provider = "resend"
    assert transport.spaceworks_mail_config.credentials["api_key"] == ("own-key" if branch == "own" else "platform-key")
    assert transport.provider_source == ("own" if branch == "own" else "platform")
