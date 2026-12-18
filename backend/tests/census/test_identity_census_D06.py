"""No provider outage can become a successful identity proof or profile refresh."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from apps.accounts import github_http, oidc_browser_http, social_jwt
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.faults_census_D06 import FAULTS, requests_fault, urllib_fault, assert_sanitized

pytestmark = [pytest.mark.area_auth, pytest.mark.area_member_accounts, pytest.mark.area_membership]


@pytest.mark.parametrize("site", sites_for("oidc"), ids=site_id)
@pytest.mark.parametrize("method", ("get", "post"))
@pytest.mark.parametrize("fault", FAULTS)
def test_oidc_transport_failure(site, method, fault, monkeypatch):
    send, reply = requests_fault(monkeypatch, oidc_browser_http.requests, method, fault)
    with pytest.raises(oidc_browser_http.OidcProviderUnavailable) as caught:
        oidc_browser_http._json_request(method, "https://provider.invalid/token",
            unavailable=oidc_browser_http.OidcProviderUnavailable)
    assert type(caught.value) is oidc_browser_http.OidcProviderUnavailable
    assert str(caught.value) == ""
    send.assert_called_once()
    assert send.call_args.kwargs["allow_redirects"] is False
    assert send.call_args.kwargs["stream"] is True
    if fault in {"http_503", "malformed"}:
        assert reply.closed is True


@pytest.mark.parametrize("site", sites_for("oidc_pinned"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_oidc_pinned_transport_failure(site, fault, monkeypatch):
    """The Clerk pin (decision 1054) fails closed exactly like the plain request: provider unavailable, the pooled response closed."""
    from apps.accounts import oidc_pinned_http
    import requests
    session = SimpleNamespace(mount=lambda *args: None, request=None, Timeout=requests.Timeout, ConnectionError=requests.ConnectionError)
    send, reply = requests_fault(monkeypatch, session, "request", fault)
    monkeypatch.setattr(oidc_pinned_http, "resolve_public", lambda host: "93.184.216.34")
    monkeypatch.setattr(oidc_pinned_http.requests, "Session", lambda: session)
    with pytest.raises(oidc_browser_http.OidcProviderUnavailable) as caught:
        oidc_browser_http._json_request("get", "https://provider.invalid/token", pinned=True,
            unavailable=oidc_browser_http.OidcProviderUnavailable)
    assert type(caught.value) is oidc_browser_http.OidcProviderUnavailable
    assert str(caught.value) == ""
    send.assert_called_once()
    assert send.call_args.kwargs["allow_redirects"] is False
    assert send.call_args.kwargs["stream"] is True
    assert send.call_args.kwargs["headers"]["Host"] == "provider.invalid"  # TLS and Host stay on the original name
    assert send.call_args.args[1].startswith("https://93.184.216.34")  # connected to the validated address only
    if fault in {"http_503", "malformed"}:
        assert reply.closed is True


def test_oidc_pinned_refuses_a_private_address_without_any_request(monkeypatch):
    from apps.accounts import oidc_pinned_http
    sent = []
    monkeypatch.setattr(oidc_pinned_http.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 443))])
    monkeypatch.setattr(oidc_pinned_http.requests, "Session", lambda: sent.append(1))
    with pytest.raises(oidc_browser_http.OidcProviderUnavailable):
        oidc_browser_http._json_request("get", "https://provider.invalid/token", pinned=True,
            unavailable=oidc_browser_http.OidcProviderUnavailable)
    assert sent == []


@pytest.mark.parametrize("site", sites_for("github_oauth"), ids=site_id)
@pytest.mark.parametrize("method", ("get", "post"))
@pytest.mark.parametrize("fault", FAULTS)
def test_github_oauth_transport_failure(site, method, fault, monkeypatch, caplog):
    send, reply = requests_fault(monkeypatch, github_http.requests, method, fault)
    with pytest.raises(github_http.GithubUnavailable) as caught:
        github_http._json_request(method, "https://provider.invalid/token", headers={})
    assert type(caught.value) is github_http.GithubUnavailable
    assert str(caught.value) == ""
    send.assert_called_once()
    assert send.call_args.kwargs["allow_redirects"] is False
    if fault in {"http_503", "malformed"}:
        assert reply.closed is True
    if fault != "http_503":
        assert [(r.getMessage(), r.operation) for r in caplog.records
                if r.name == github_http.__name__] == [("github_http_unavailable", method)]
    assert_sanitized(caplog.records)


@pytest.mark.parametrize("site", sites_for("social_jwks"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_social_jwks_failure(site, fault, monkeypatch):
    send, reply = requests_fault(monkeypatch, social_jwt.requests, "get", fault)
    with pytest.raises(social_jwt.SocialProviderUnavailable) as caught:
        social_jwt._fetch_jwks("census-d06", "https://provider.invalid/jwks", refresh=True)
    assert type(caught.value) is social_jwt.SocialProviderUnavailable
    assert str(caught.value) == "Identity provider is unavailable."
    send.assert_called_once()
    assert send.call_args.kwargs["allow_redirects"] is False
    if fault in {"http_503", "malformed"}:
        assert reply.closed is True


def _profile_params():
    for site in sites_for("github_profile"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(_profile_params()))
def test_github_profile_failure(site, fault, monkeypatch, settings, caplog):
    module = import_module(site.module)
    settings.GITHUB_API_TOKEN = "private"
    send, reply = urllib_fault(monkeypatch, module.urllib.request, fault)
    result = getattr(module, site.owner)("Example")
    assert result is None
    send.assert_called_once()
    expected = {
        "fetch_total": "github_contributions_failed", "fetch_calendar": "public_profile.github_fetch_failed",
        "fetch_database_id": "public_profile.github_id_fetch_failed",
    }[site.owner]
    assert [r.getMessage() for r in caplog.records if r.name == module.__name__] == [expected]
    assert_sanitized(caplog.records)
    if fault == "malformed":
        assert reply.closed is True
