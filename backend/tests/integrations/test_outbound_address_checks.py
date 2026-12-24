"""The four older outgoing-address checks refuse what the shared outbound policy refuses (B13-r2 F5)."""
import socket

import pytest

from apps.accounts import oidc_pinned_http
from apps.accounts.hosted_idp_config import assert_public_jwks_host
from apps.accounts.social_jwt import SocialProviderUnavailable
from apps.admin_api import import_sources_sheets
from apps.analytics import grafana_client
from apps.integrations.smtp_validation import peer_address_allowed
from apps.integrations.webhook_validation import _is_forbidden_address

REFUSED = ["64:ff9b::a9fe:a9fe", "224.0.0.1", "fec0::1", "::ffff:10.0.0.1"]
PUBLIC = "93.184.216.34"


def _answers(monkeypatch, address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    sockaddr = (address, 443, 0, 0) if ":" in address else (address, 443)
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *args, **kwargs: [(family, socket.SOCK_STREAM, 6, "", sockaddr)])


@pytest.mark.parametrize("address", REFUSED)
def test_every_check_refuses_the_address(address, monkeypatch, settings):
    import ipaddress

    settings.DEBUG = False
    _answers(monkeypatch, address)
    with pytest.raises(oidc_pinned_http.PinnedHostRefused):
        oidc_pinned_http.resolve_public("idp.example.com")
    with pytest.raises(SocialProviderUnavailable):
        assert_public_jwks_host("https://idp.example.com/keys")
    assert _is_forbidden_address(address)
    assert not peer_address_allowed(ipaddress.ip_address(address))
    with pytest.raises(import_sources_sheets.SheetImportError):
        import_sources_sheets._public_addresses("docs.example.com")
    with pytest.raises(grafana_client.GrafanaUnreachable):
        grafana_client.check_host("https://grafana.example.com", allow_private=False)


@pytest.mark.parametrize("address", ["169.254.169.254", "fd00:ec2::254", "224.0.0.1"])
def test_the_private_grafana_option_still_refuses_metadata(address, monkeypatch):
    _answers(monkeypatch, address)
    with pytest.raises(grafana_client.GrafanaUnreachable):
        grafana_client.check_host("https://grafana.example.com", allow_private=True)


@pytest.mark.parametrize("address", ["10.1.2.3", "127.0.0.1", "fd12::5"])
def test_the_private_grafana_option_admits_a_private_host(address, monkeypatch):
    _answers(monkeypatch, address)
    assert str(grafana_client.check_host("https://grafana.internal", allow_private=True)) == address


def test_every_check_accepts_a_public_address(monkeypatch):
    import ipaddress

    _answers(monkeypatch, PUBLIC)
    assert oidc_pinned_http.resolve_public("idp.example.com") == PUBLIC
    assert_public_jwks_host("https://idp.example.com/keys")
    assert not _is_forbidden_address(PUBLIC)
    assert peer_address_allowed(ipaddress.ip_address(PUBLIC))
    assert [str(found) for found in import_sources_sheets._public_addresses("docs.example.com")] == [PUBLIC]
    assert str(grafana_client.check_host("https://grafana.example.com", allow_private=False)) == PUBLIC
