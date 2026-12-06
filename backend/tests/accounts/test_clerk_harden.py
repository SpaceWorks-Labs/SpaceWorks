"""CLERK-HARDEN (decision 1054): pinned connections, full-netloc checks, secret hygiene, auto-link, auth method."""

import socket

import pytest
import requests
from django.core.cache import cache

from apps.accounts import oidc_pinned_http
from apps.accounts.models import SocialIdentity, User
from apps.accounts.models_oidc import OidcProvider
from apps.accounts.oidc_browser_http import OidcProviderUnavailable, exchange_code
from apps.accounts.social_jwt import SocialProviderUnavailable, _fetch_jwks
from apps.audit.models import AuditLog
from tests.accounts.clerk_helpers import CLIENT_ID, FRONTEND_API, SECRET, Idp, clerk_row, discovery, id_token, switch_on
from tests.accounts.oidc_browser_helpers import ORIGIN, REDIRECT_URI
from tests.accounts.test_clerk_signin import begin, finish, verified_owner

pytestmark = pytest.mark.django_db
PUBLIC = [(2, 1, 6, "", ("93.184.216.34", 443))]
PRIVATE = [(2, 1, 6, "", ("10.0.0.5", 443))]
API = "/api/v1/admin/platform/oidc-providers"


@pytest.fixture(autouse=True)
def _env(settings):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    settings.AUTH_COOKIE_SECURE = False
    cache.clear()
    switch_on()


def _exchange(row, document):
    return exchange_code(row, document, code="c", redirect_uri=REDIRECT_URI, code_verifier="v")


# V1 -- other ports and DNS rebinding

@pytest.mark.parametrize("name", ["token_endpoint", "authorization_endpoint"])
@pytest.mark.parametrize("host", ["clerk.example.com:6379", "clerk.example.com:443", "clerk.example.com:99999"])
def test_endpoint_on_another_port_is_refused(monkeypatch, name, host):
    row = clerk_row()
    idp = Idp(monkeypatch, row, document={**discovery(row), name: f"https://{host}/oauth/x"})
    assert begin().status_code == 503 and idp.posts == []


def test_a_host_that_turns_private_after_validation_gets_no_request(monkeypatch):
    row = clerk_row()
    answers = iter([PUBLIC])
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: next(answers, PRIVATE))
    sent = []
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: sent.append(a))
    from apps.accounts.hosted_idp_config import assert_public_jwks_host

    assert_public_jwks_host(row.issuer)  # public when validated
    with pytest.raises(OidcProviderUnavailable):  # private by the time of the POST
        _exchange(row, discovery(row))
    assert sent == []


def test_jwks_fetch_is_pinned_and_refuses_a_private_resolution(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: PRIVATE)
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("sent"))
    with pytest.raises(SocialProviderUnavailable):
        _fetch_jwks("oidc:clerk", f"{FRONTEND_API}/.well-known/jwks.json", refresh=True, pinned=True)


def test_pinned_request_connects_to_the_validated_address_without_redirects(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: PUBLIC)
    seen = {}

    def fake(self, method, url, **kwargs):
        seen.update(method=method, url=url, **kwargs)
        return "ok"
    monkeypatch.setattr(requests.Session, "request", fake)
    assert oidc_pinned_http.pinned_request("post", f"{FRONTEND_API}/oauth/token", data={"a": 1}) == "ok"
    assert seen["url"] == "https://93.184.216.34/oauth/token" and seen["headers"]["Host"] == "clerk.example.com"
    assert seen["allow_redirects"] is False


@pytest.mark.parametrize("url", ["http://clerk.example.com/x", "https://clerk.example.com:8443/x"])
def test_pinned_request_refuses_non_443_https(url):
    with pytest.raises(oidc_pinned_http.PinnedHostRefused):
        oidc_pinned_http.pinned_request("get", url)


def test_one_private_address_among_public_ones_refuses(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: PUBLIC + PRIVATE)
    with pytest.raises(oidc_pinned_http.PinnedHostRefused):
        oidc_pinned_http.resolve_public("clerk.example.com")


# V2 -- a repointed config never carries the old secret

def test_repointing_the_frontend_url_blanks_the_secret():
    row = clerk_row()
    row.hosted_project = "https://other.example.com"
    row.save()
    row.refresh_from_db()
    assert row.issuer == "https://other.example.com" and row.client_secret == ""


def test_a_new_secret_in_the_same_save_is_kept_and_unrelated_edits_keep_the_old_one():
    row = clerk_row()
    row.display_name = "Renamed"
    row.save()
    row.refresh_from_db()
    assert row.get_client_secret() == SECRET
    row.hosted_project = "https://other.example.com"
    row.set_client_secret("brand-new-secret")
    row.save()
    row.refresh_from_db()
    assert row.get_client_secret() == "brand-new-secret"


def test_leaving_clerk_blanks_the_secret():
    row = clerk_row()
    row.kind = "oidc"
    row.issuer, row.jwks_url = "https://idp.example.com", "https://idp.example.com/jwks"
    row.save()
    row.refresh_from_db()
    assert row.client_secret == ""


def test_console_repoint_blanks_the_secret_and_audits_field_names_only():
    from tests.accounts.test_clerk_config import client_for_superadmin

    client = client_for_superadmin()
    row = clerk_row()
    done = client.patch(f"{API}/{row.pk}", {"hosted_project": "https://other.example.com"}, format="json")
    assert done.status_code == 200 and done.data["client_secret_set"] is False
    row.refresh_from_db()
    assert row.client_secret == ""
    meta = AuditLog.objects.filter(action="platform.oidc_provider_saved").latest("pk").meta
    assert "client_secret" in meta["changed_fields"] and SECRET not in str(meta)


def test_a_secret_starting_with_fernet_is_still_encrypted():
    row = clerk_row(secret="fernet:not-really-ciphertext")
    assert row.client_secret != "fernet:not-really-ciphertext"
    assert row.get_client_secret() == "fernet:not-really-ciphertext"


# O1 -- auto-link defaults off for Clerk

def test_console_and_admin_create_clerk_with_auto_link_off_unless_turned_on():
    from tests.accounts.test_clerk_config import client_for_superadmin

    client = client_for_superadmin()
    body = {"slug": "clerk", "display_name": "Clerk", "kind": "clerk", "hosted_project": FRONTEND_API,
            "client_id": CLIENT_ID}
    assert client.post(API, body, format="json").data["allow_auto_link"] is False
    OidcProvider.objects.all().delete()
    assert client.post(API, {**body, "allow_auto_link": True}, format="json").data["allow_auto_link"] is True

    from apps.accounts.admin_social import OidcProviderForm

    OidcProvider.objects.all().delete()
    form = OidcProviderForm(data={"slug": "clerk", "display_name": "Clerk", "kind": "clerk",
                                  "hosted_project": FRONTEND_API, "client_id": CLIENT_ID,
                                  "is_enabled": "on", "allow_auto_link": "on", "upstream_providers": "[]"})
    assert form.is_valid(), form.errors
    assert form.save().allow_auto_link is False


def test_verified_clerk_email_does_not_sign_in_as_the_account_when_auto_link_is_off(monkeypatch):
    owner = verified_owner()
    row = clerk_row(allow_auto_link=False)
    idp = Idp(monkeypatch, row)
    started = begin()
    idp.token = id_token(row, started.data["nonce"])
    callback = finish(started)
    assert callback.status_code == 409 and callback.data["code"] == "account_link_required"
    assert "refresh_token" not in callback.cookies and not owner.social_identities.exists()
    assert not SocialIdentity.objects.filter(provider="oidc:clerk").exists()
    assert User.objects.filter(email=owner.email).count() == 1


# O3 -- token endpoint authentication comes from discovery

def _post(monkeypatch, secret=SECRET, methods="absent"):
    row = clerk_row(secret=secret)
    document = discovery(row)
    if methods != "absent":
        document["token_endpoint_auth_methods_supported"] = methods
    idp = Idp(monkeypatch, row)
    idp.token = "x"
    return row, document, idp


def _basic(idp):
    return idp.headers[0].get("Authorization", "")


@pytest.mark.parametrize("methods", [["client_secret_post", "client_secret_basic"], ["client_secret_basic"]])
def test_basic_is_preferred_when_offered(monkeypatch, methods):
    row, document, idp = _post(monkeypatch, methods=methods)
    _exchange(row, document)
    assert _basic(idp).startswith("Basic ") and "client_secret" not in idp.posts[0][1]


def test_post_is_used_when_basic_is_not_offered(monkeypatch):
    row, document, idp = _post(monkeypatch, methods=["client_secret_post"])
    _exchange(row, document)
    assert idp.posts[0][1]["client_secret"] == SECRET and _basic(idp) == ""


def test_secret_with_only_none_offered_sends_no_secret(monkeypatch):
    row, document, idp = _post(monkeypatch, methods=["none"])
    _exchange(row, document)
    assert "client_secret" not in idp.posts[0][1] and _basic(idp) == ""


def test_secret_with_no_usable_method_is_refused_without_a_request(monkeypatch):
    row, document, idp = _post(monkeypatch, methods=["private_key_jwt"])
    with pytest.raises(OidcProviderUnavailable):
        _exchange(row, document)
    assert idp.posts == []


@pytest.mark.parametrize("methods", ["absent", ["none"], [], ["private_key_jwt"]])
def test_blank_secret_uses_none_with_pkce(monkeypatch, methods):
    row, document, idp = _post(monkeypatch, secret="", methods=methods)
    _exchange(row, document)
    assert "client_secret" not in idp.posts[0][1] and _basic(idp) == ""
    assert idp.posts[0][1]["code_verifier"] == "v"


def test_blank_secret_with_an_endpoint_that_requires_one_is_refused(monkeypatch):
    row, document, idp = _post(monkeypatch, secret="", methods=["client_secret_basic", "client_secret_post"])
    with pytest.raises(OidcProviderUnavailable):
        _exchange(row, document)
    assert idp.posts == []


def test_control_admin_repoint_audits_the_blanked_secret_by_field_name(rf):
    from types import SimpleNamespace

    from django.contrib.admin.sites import AdminSite

    from apps.accounts.admin_social import OidcProviderAdmin
    from tests.r2_superadmin_local.helpers import superadmin

    row = clerk_row()
    row.hosted_project = "https://other.example.com"
    request = rf.post("/control/")
    request.user = superadmin("clerk-admin-root")
    form = SimpleNamespace(changed_data=["hosted_project"])
    OidcProviderAdmin(OidcProvider, AdminSite()).save_model(request, row, form, True)
    row.refresh_from_db()
    assert row.client_secret == ""
    meta = AuditLog.objects.filter(action="platform.oidc_provider_saved").latest("pk").meta
    assert meta["via"] == "control" and meta["changed_fields"] == ["client_secret", "hosted_project"]
    assert SECRET not in str(meta)
