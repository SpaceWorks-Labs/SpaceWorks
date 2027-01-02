"""Run the reviewed social self/protocol cases with their real credentials."""
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tests.census.inventory_census_D07 import answer, send


DEVICE_START = "social-github-device-start"
GITHUB_LINK = "social-github-link-start"
OIDC_START = "social-oidc-browser-start"
OIDC_LINK = "social-oidc-link-start"
LINK_CALLBACK = "social-link-callback"
LIST = "social-providers"
DELETE = "social-provider-detail"
CASES = {(name, "POST") for name in (DEVICE_START, GITHUB_LINK, OIDC_START, OIDC_LINK, LINK_CALLBACK)} | {
    (LIST, "GET"), (DELETE, "DELETE"),
}
START_WITNESS = (200, None, ("authorization_url", "state", "expires_in"))


def assert_attempt(data, *, provider, nonce, redirect, binding=""):
    # 1290 sweep: prove state, nonce, PKCE and session binding from the persisted browser attempt; backend/apps/accounts/oidc_browser_attempts.py:40-86 and social_link_browser.py:26-56
    from apps.accounts.models_oidc_browser import OidcBrowserAttempt
    from apps.accounts.oidc_browser_attempts import _digest, nonce_digest
    from apps.accounts.github_native import s256
    from tests.accounts.oidc_browser_helpers import ORIGIN

    row = OidcBrowserAttempt.objects.get(state_digest=_digest("state", data["state"]))
    assert (row.provider, row.nonce_digest, row.origin, row.redirect_uri, row.consumed_at) == (
        provider, nonce_digest(nonce, binding), ORIGIN, redirect, None)
    url = urlsplit(data["authorization_url"])
    target = ("github.com", "/login/oauth/authorize") if provider == "github" else ("idp.example.test", "/authorize")
    assert (url.scheme, url.netloc, url.path) == ("https", *target)
    query = parse_qs(url.query)
    assert query["state"] == [data["state"]] and query["redirect_uri"] == [redirect]
    assert query["code_challenge_method"] == ["S256"] and query["code_challenge"] == [s256(row.code_verifier)]
    assert data["expires_in"] > 0
    return row


def browser_command(op, client, actor):
    from apps.accounts.models_social import SocialIdentity
    from apps.accounts.tokens import SpaceWorksAccessToken
    from tests.accounts.oidc_browser_helpers import REDIRECT_URI
    from tests.accounts.test_github_auth import NONCE, REDIRECT
    from tests.accounts.test_social_link_browser import LINK_START
    from tests.census.assertions_census_D07 import require_success

    name = op.bare_name
    token = SpaceWorksAccessToken(client._credentials["HTTP_AUTHORIZATION"].split()[1])
    binding = f"{actor.pk}:{token['sid']}"
    if name == OIDC_START:
        binding = ""
    if name in {OIDC_START, OIDC_LINK}:
        data = require_success(op, send(client, op, bindings={"slug": "campus"},
                                       body={"redirect_uri": REDIRECT_URI})).data
        assert_attempt(data, provider="oidc:campus", nonce=data["nonce"], redirect=REDIRECT_URI, binding=binding)
        return
    body = {"redirect_uri": REDIRECT, "nonce": NONCE}
    if name == GITHUB_LINK:
        data = require_success(op, send(client, op, body=body)).data
        assert_attempt(data, provider="github", nonce=NONCE, redirect=REDIRECT, binding=binding)
        return

    # 1290 sweep: redeem a real same-session attempt and parse GitHub's verified subject before linking the addressed person; backend/apps/accounts/views_social_link_browser.py:80-100 and github_http.py:24-66
    started = require_success(op, client.post(LINK_START, body, format="json"), START_WITNESS).data
    attempt = assert_attempt(started, provider="github", nonce=NONCE, redirect=REDIRECT, binding=binding)

    def github(method, url, *, headers, data=None):
        if (method, url) == ("post", "https://github.com/login/oauth/access_token"):
            assert (data["code"], data["redirect_uri"], data["code_verifier"]) == (
                "d07-link-code", REDIRECT, attempt.code_verifier)
            return {"access_token": "d07-provider-token"}
        assert headers["Authorization"] == "Bearer d07-provider-token"
        if (method, url) == ("get", "https://api.github.com/user"):
            return {"id": actor.pk, "name": actor.display_name}
        assert (method, url) == ("get", "https://api.github.com/user/emails")
        return [{"email": actor.email, "primary": True, "verified": True}]

    with patch("apps.accounts.github_http._json_request", side_effect=github):
        result = require_success(op, send(client, op,
            body={"code": "d07-link-code", "state": started["state"], "nonce": NONCE}))
    assert result.data["provider"] == "github" and not result.cookies
    assert SocialIdentity.objects.get(user=actor, provider="github").provider_sub == str(actor.pk)
    attempt.refresh_from_db()
    assert attempt.consumed_at is not None


def device_start(op, browser, refusal):
    from rest_framework.test import APIClient
    from apps.accounts.attestation import challenge_digest
    from apps.accounts.github_native import _bound, s256
    from apps.accounts.models_social import SocialLoginNonce
    from apps.accounts.social_nonces import nonce_digest
    from tests.accounts.test_native_github_0120 import REDIRECT
    from tests.accounts.test_social_first_grant import issue_challenge
    from tests.census.assertions_census_D07 import require_success

    # 1290 sweep: prove browser-header refusal and the first-grant PKCE attempt against a real attestation challenge; backend/apps/accounts/views_github_native.py:60-81 and github_native.py:54-76
    client = APIClient()
    challenge = issue_challenge(client)
    pkce = s256("d07-device-verifier" * 4)
    body = {"client_platform": "ios", "challenge": challenge, "code_challenge": pkce}
    refusal(browser, body=body, detail="Browser credential transport is not allowed on device auth routes.")
    data = require_success(op, send(client, op, body=body)).data
    row = SocialLoginNonce.objects.get(provider="github", nonce_digest=nonce_digest(_bound(data["state"], pkce)))
    assert (row.delivery, row.client_platform, row.device_grant_id, row.consumed_at) == ("device", "ios", None, None)
    assert row.attestation_challenge.challenge_digest == challenge_digest(challenge) and data["expires_in"] > 0
    url = urlsplit(data["authorization_url"])
    params = parse_qs(url.query)
    assert (url.scheme, url.netloc, url.path) == ("https", "github.com", "/login/oauth/authorize")
    assert data["redirect_uri"] == REDIRECT and params["redirect_uri"] == [REDIRECT]
    assert params["state"] == [data["state"]] and params["code_challenge"] == [pkce]
    assert params["code_challenge_method"] == ["S256"]


def identity_command(op, client, actor):
    from apps.accounts.models_social import SocialIdentity
    from tests.census.adapters.d07_sweep_batch13_accounts import prove_identity
    from tests.census.assertions_census_D07 import require_success

    # 1290 sweep: provide an actor-owned provider and a separate usable credential for unlink; backend/apps/accounts/views_social_identities.py:45-48,105-118 and services_social_identity.py:148-162
    row = SocialIdentity.objects.create(user=actor, provider="github", provider_sub=f"d07-{actor.pk}")
    if op.bare_name == LIST:
        result = require_success(op, send(client, op))
        assert [entry["provider"] for entry in result.data] == [row.provider]
    else:
        actor.set_password("D07 alternate sign-in 1290!")
        actor.save(update_fields=["password"])
        prove_identity(client, actor, "D07 alternate sign-in 1290!")
        require_success(op, send(client, op, bindings={"provider": "github"}))
        assert not SocialIdentity.objects.filter(pk=row.pk).exists()


def assert_protocol(op, world, settings, transport, refused_request):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from cryptography.fernet import Fernet
    from django.db import transaction
    from rest_framework.test import APIClient
    from apps.accounts.models_social import PlatformSocialAuthSettings
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.accounts.oidc_browser_helpers import JsonResponse, ORIGIN, make_provider, metadata
    from tests.census.adapters.d07_authority import policy_for, recorded_authority, verify_policy
    from tests.census.adapters.d07_sweep_account_protocols import native_deployment
    from tests.census.assertions_census_D07 import rollback_block

    name = op.bare_name
    settings.CORS_ALLOWED_ORIGINS = [*settings.CORS_ALLOWED_ORIGINS, ORIGIN]

    def refuse(client, *, detail, body=None, bindings=None):
        response = refused_request(client, SimpleNamespace(operation=op, bindings=bindings or {}, body=body))
        assert (*answer(response), str(response.data["detail"])) == (403, "permission_denied", detail)

    with rollback_block():
        provider_io = nullcontext()
        if name == DEVICE_START:
            provider_io = native_deployment(settings, github=True)
        elif name in {GITHUB_LINK, LINK_CALLBACK}:
            settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
            config = PlatformSocialAuthSettings.load()
            config.github_client_id = "d07-link-client"
            config.set_github_client_secret("d07-link-secret")
            config.save()
        elif name in {OIDC_START, OIDC_LINK}:
            provider = make_provider()

            def discovery(url, **kwargs):
                assert url == f"{provider.issuer}/.well-known/openid-configuration" and not kwargs["allow_redirects"]
                return JsonResponse(metadata(provider))

            provider_io = patch("apps.accounts.oidc_browser_http.requests.get", side_effect=discovery)
        with provider_io:
            for role in ROLE_CATALOG:
                actor = world.actors[role.slug]
                actor = type(actor).objects.get(pk=actor.pk)
                browser, native = (world.transports[role.slug][key] for key in ("browser", "native"))
                with rollback_block(), recorded_authority(actor, world.home.pk) as log:
                    # 1290 sweep: prove fixed-tenant refusal separately, then exercise the route on its supported transport; backend/apps/makerspaces/origin_scope.py:139-142 and backend/apps/accounts/views_social_identities.py:45-48,105-118
                    if transport == "native":
                        bindings = ({"slug": "campus"} if name in {OIDC_START, OIDC_LINK} else
                                    {"provider": "github"} if name == DELETE else {})
                        refuse(native, bindings=bindings, detail="Makerspace target could not be resolved.")
                    if name == DEVICE_START:
                        device_start(op, browser, refuse)
                    elif name in {LIST, DELETE}:
                        client = (APIClient(HTTP_AUTHORIZATION=native._credentials["HTTP_AUTHORIZATION"])
                                  if transport == "native" else browser)
                        identity_command(op, client, actor)
                    else:
                        browser_command(op, browser, actor)
                    verify_policy(policy_for(op), log)
                    transaction.set_rollback(True)
        transaction.set_rollback(True)
