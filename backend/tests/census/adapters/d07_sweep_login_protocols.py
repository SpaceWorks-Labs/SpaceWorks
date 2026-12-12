"""Per-role proofs for login endpoints with distinct declared response branches."""
from contextlib import nullcontext
from datetime import timedelta
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import patch

from tests.census.inventory_census_D07 import answer, send


SOCIAL = {"social-apple": "apple", "social-google": "google", "social-oidc": "oidc:d07-census"}
# 1290 sweep: exercise the mounted browser-start protocol in both transport cases; backend/apps/accounts/views_github.py:45-65 and backend/apps/makerspaces/origin_scope.py:139-142
GITHUB_START = "social-github-browser-start"
LOGIN_PROTOCOLS = frozenset({*SOCIAL, "auth-login", GITHUB_START, "social-github-browser-callback"})
ORIGIN = "http://localhost:5000"
MFA_FIELDS = ("mfa_required", "enrollment_required", "challenge", "expires_in")


def is_login_protocol(op, transport=None):
    # 1290 sweep: exercise password, OAuth and attested sign-in using fresh proof rather than a staff bearer; backend/apps/accounts/views_login.py:52-76, views_social_login.py:97-181 and views_phone.py:137-150
    return op.method == "POST" and (op.bare_name in LOGIN_PROTOCOLS or (
        op.bare_name == "auth-phone-login-confirm" and transport in {None, "native", "browser"}))


def require_declared_result(op, response, fields):
    # 1290 sweep: require every mandatory field in the chosen 200 branch and verify device-specific optional fields; backend/apps/accounts/views_login.py:37-50, views_phone.py:120-134 and views_social_login.py:62-64
    from tests.census.adapters.d09_schema import schema_view
    from tests.census.assertions_census_D07 import require_success

    view, inspector = schema_view(op)
    declaration = inspector.get_response_serializers()[200]
    wanted = set(fields)
    for schema in declaration.serializers:
        branch = schema() if isinstance(schema, type) else schema
        documented = {name for name, field in branch.fields.items() if not field.write_only}
        required = {name for name in documented if branch.fields[name].required or branch.fields[name].read_only}
        if required <= wanted <= documented:
            return require_success(op, response, (200, None, fields))
    raise AssertionError((op.key, type(view).__name__, "sign-in witness is absent from the declared 200 branches", fields))


def assert_result(op, response, actor, *, staff, device=False, extra=(), declared=None):
    # 1290 sweep: witness a stored challenge or the account-bound session from the appropriate declared branch; backend/apps/accounts/serializers_mfa.py:11-24, serializers_social.py:139-147 and serializers_device.py:101-110
    from rest_framework_simplejwt.tokens import AccessToken
    from apps.accounts.mfa_challenges import digest
    from apps.accounts.models import DeviceGrant
    from apps.accounts.models_mfa import MFAChallenge

    if staff:
        require_declared_result(op, response, MFA_FIELDS)
        data = response.data
        assert (data["mfa_required"], data["enrollment_required"]) == (True, False)
        assert not {"access", "refresh", "device_grant"} & data.keys() and not response.cookies
        assert MFAChallenge.objects.get(token_digest=digest(data["challenge"])).user_id == actor.pk
        return
    fields = ("access", "user", *extra)
    if device:
        fields += ("refresh", "device_grant")
    # 1273 lane 5: the web branch of PhoneLoginResult is documented as MFACompletedSerializer (required: access, surface, user), so `declared`
    # names the documented required fields (MFACompletedSerializer: access, surface, user)
    require_declared_result(op, response, declared or fields)
    data = response.data
    assert data["user"]["id"] == actor.pk and AccessToken(data["access"])["surface"] == "member"
    if device:
        assert data["refresh"] and not response.cookies
        assert DeviceGrant.objects.get(pk=data["device_grant"]["id"], authority="member").user_id == actor.pk
    else:
        from apps.accounts.session_context import PERSON, cookie_name
        assert response.cookies[cookie_name(PERSON)]["httponly"]
        assert "refresh" not in data


def identity_provider(name, settings, *, device):
    # 1290 sweep: sign an account-specific token and stub only the provider's JWKS HTTP response; backend/apps/accounts/social_jwt.py:33-62,88-127 and social_nonces.py:65-103
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from apps.accounts.models_social import PlatformSocialAuthSettings
    from tests.accounts.test_oidc_auth import make_provider
    from tests.accounts.test_social_first_grant import APP_ID, configure_native_social

    if device:
        configure_native_social(settings)
    provider = SOCIAL[name]
    url = "https://d07-identity.example.test/jwks"
    if provider.startswith("oidc:"):
        oidc = make_provider("d07-census", jwks_url=url)
        issuer, audience = oidc.issuer, oidc.client_id
    else:
        row = PlatformSocialAuthSettings.load()
        if provider == "google":
            row.google_web_client_id = row.google_ios_client_id = "d07-google-audience"
            issuer, audience = "https://accounts.google.com", row.google_web_client_id
            settings.SOCIAL_GOOGLE_JWKS_URL = url
        else:
            row.apple_service_id, row.apple_native_app_ids = "d07.apple.web", [APP_ID]
            issuer, audience = "https://appleid.apple.com", APP_ID if device else row.apple_service_id
            settings.SOCIAL_APPLE_JWKS_URL = url
        row.save()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    kid = "d07-login"
    jwk = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())), "kid": kid}
    payload = json.dumps({"keys": [jwk]}).encode()

    def jwks(request_url, **kwargs):
        assert request_url == url
        return SimpleNamespace(status_code=200, headers={"Content-Length": str(len(payload))}, raw=BytesIO(payload),
                               close=lambda: None)

    def sign(subject, email, nonce):
        from django.utils import timezone
        now = timezone.now()
        return jwt.encode({"sub": subject, "email": email, "email_verified": True, "nonce": nonce,
                           "iss": issuer, "aud": audience, "iat": now, "exp": now + timedelta(minutes=5)},
                          key, algorithm="RS256", headers={"kid": kid})

    return sign, patch("apps.accounts.social_jwt.requests.get", side_effect=jwks)


def social_login(op, client, actor, *, staff, device, sign):
    # 1290 sweep: start and redeem a real origin- or attestation-bound nonce for the role's linked identity; backend/apps/accounts/views_social_login.py:73-84,121-181
    from apps.accounts.models_social import SocialIdentity, SocialLoginNonce
    from apps.accounts.social_nonces import nonce_digest
    from tests.accounts.test_native_github_0120 import attestation_echo
    from tests.accounts.test_social_first_grant import NONCE_URL, issue_challenge
    from tests.census.assertions_census_D07 import require_success

    provider = SOCIAL[op.bare_name]
    subject = f"census-{actor.pk}"
    SocialIdentity.objects.create(user=actor, provider=provider, provider_sub=subject)
    body = {"surface": "member", "delivery": "device" if device else "web", "client_platform": "ios" if device else "web"}
    if device:
        body["challenge"] = issue_challenge(client)
    nonce_response = client.post(NONCE_URL, {"provider": provider, **body}, format="json")
    require_success(op, nonce_response, (200, None, ("nonce", "expires_in")))
    nonce = nonce_response.data["nonce"]
    body.update(nonce=nonce, id_token=sign(subject, actor.email, nonce))
    if device:
        body["attestation"] = {"assertion": "opaque"}
    bindings = {"slug": provider.split(":", 1)[1]} if provider.startswith("oidc:") else None
    with patch("apps.accounts.attestation_apple.requests.post", side_effect=attestation_echo) if device else nullcontext():
        response = send(client, op, body=body, bindings=bindings)
    assert_result(op, response, actor, staff=staff, device=device, extra=("outcome",))
    assert SocialLoginNonce.objects.get(nonce_digest=nonce_digest(nonce)).consumed_at is not None


def github_login(op, actor, *, staff, device):
    # 1290 sweep: use the origin-bound browser callback, and verify a direct native callback cannot redeem the attempt; backend/apps/accounts/views_github.py:76-121 and oidc_browser_attempts.py:95-128
    from rest_framework.test import APIClient
    from apps.accounts.models_social import SocialIdentity
    from tests.accounts.test_github_auth import NONCE, REDIRECT, START
    from tests.census.assertions_census_D07 import require_success

    SocialIdentity.objects.create(user=actor, provider="github", provider_sub=str(actor.pk))
    browser = APIClient(HTTP_ORIGIN=ORIGIN)

    def attempt():
        started = browser.post(START, {"redirect_uri": REDIRECT, "nonce": NONCE}, format="json")
        require_success(op, started, (200, None, ("state", "authorization_url", "expires_in")))
        return {"code": "d07-provider-code", "state": started.data["state"], "nonce": NONCE}

    def github(method, url, *, headers, data=None):
        if (method, url) == ("post", "https://github.com/login/oauth/access_token"):
            assert data["redirect_uri"] == REDIRECT and data["code_verifier"]
            return {"access_token": "d07-provider-token"}
        assert headers["Authorization"] == "Bearer d07-provider-token"
        if (method, url) == ("get", "https://api.github.com/user"):
            return {"id": actor.pk, "name": actor.display_name}
        assert (method, url) == ("get", "https://api.github.com/user/emails")
        return [{"email": actor.email, "primary": True, "verified": True}]

    if device:
        with patch("apps.accounts.github_http._json_request") as outbound:
            refused = send(APIClient(), op, body=attempt())
            assert answer(refused) == (401, "social_invalid") and not refused.cookies
            outbound.assert_not_called()
    with patch("apps.accounts.github_http._json_request", side_effect=github):
        result = send(browser, op, body=attempt())
    assert_result(op, result, actor, staff=staff, extra=("outcome",))


def phone_login(op, client, actor, *, staff, device=True):
    # 1290 sweep: redeem the delivered OTP against its live attestation challenge; backend/apps/accounts/services_phone_login.py:27-65 and views_phone.py:137-150
    from django.utils import timezone
    from apps.accounts.models_phone import PhoneVerificationChallenge
    from tests.accounts.test_native_github_0120 import attestation_echo
    from tests.accounts.test_phone_auth_p8 import LOGIN_START, NUMBER, code_from
    from tests.accounts.test_social_first_grant import issue_challenge
    from tests.census.assertions_census_D07 import require_success

    actor.phone_e164 = NUMBER
    actor.save(update_fields=["phone_e164"])
    type(actor).objects.filter(pk=actor.pk).update(phone_verified_at=timezone.now())
    if device:
        body = {"phone": NUMBER, "delivery": "device", "client_platform": "ios", "challenge": issue_challenge(client)}
    else:  # 1273 lane 5: the browser transport signs in with the web delivery (cookie session); no attestation challenge exists
        body = {"phone": NUMBER}
    sent = []

    def capture(*, to, body):
        assert to == NUMBER
        sent.append({"body": body})
        return True

    with patch("apps.accounts.services_phone.send_sms", side_effect=capture):
        require_success(op, client.post(LOGIN_START, body, format="json"), (200, None, ("detail",)))
    body.update(code=code_from(sent))
    if device:
        body.update(attestation={"assertion": "opaque"})
        with patch("apps.accounts.attestation_apple.requests.post", side_effect=attestation_echo):
            response = send(client, op, body=body)
    else:
        response = send(client, op, body=body)
    assert_result(op, response, actor, staff=staff, device=device, declared=None if device else ("access", "surface", "user"))
    assert PhoneVerificationChallenge.objects.get(user=actor, purpose="login").consumed_at is not None


def github_browser_start(op, browser, native):
    # 1290 sweep: prove fixed-tenant native rejection and the browser's persisted, origin-bound OAuth start; backend/apps/makerspaces/origin_scope.py:139-142 and backend/apps/accounts/github_browser.py:41-66
    from urllib.parse import parse_qs, urlsplit
    from apps.accounts.models_oidc_browser import OidcBrowserAttempt
    from apps.accounts.oidc_browser_attempts import _digest, nonce_digest
    from tests.accounts.test_github_auth import NONCE, REDIRECT
    from tests.census.assertions_census_D07 import require_success
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

    body = {"redirect_uri": REDIRECT, "nonce": NONCE}
    if native is not None:
        before = domain_audit_count()
        with no_domain_writes(route_name=op.bare_name):
            refused = send(native, op, body=body)
        assert answer(refused) == (403, "permission_denied")
        assert refused.data["detail"] == "Makerspace target could not be resolved."
        assert domain_audit_count() == before
    response = require_success(op, send(browser, op, body=body))
    data = response.data
    attempt = OidcBrowserAttempt.objects.get(state_digest=_digest("state", data["state"]))
    assert (attempt.provider, attempt.origin, attempt.redirect_uri, attempt.nonce_digest) == (
        "github", ORIGIN, REDIRECT, nonce_digest(NONCE))
    url = urlsplit(data["authorization_url"])
    query = parse_qs(url.query)
    assert (url.scheme, url.netloc, url.path) == ("https", "github.com", "/login/oauth/authorize")
    assert query["state"] == [data["state"]] and query["redirect_uri"] == [REDIRECT]
    assert query["code_challenge_method"] == ["S256"] and query["code_challenge"][0]
    assert data["expires_in"] > 0


def assert_login_protocol(op, world, settings, transport):
    from cryptography.fernet import Fernet
    from django.core.cache import cache
    from django.db import transaction
    from rest_framework.test import APIClient
    from apps.accounts.models_social import PlatformSocialAuthSettings
    from apps.integrations.models_sms import PlatformSmsSettings
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.accounts.test_social_first_grant import configure_native_social
    from tests.census.assertions_census_D07 import rollback_block

    name, device = op.bare_name, transport == "native"
    settings.CORS_ALLOWED_ORIGINS = [*settings.CORS_ALLOWED_ORIGINS, ORIGIN]
    if name in {GITHUB_START, "social-github-browser-callback", "auth-phone-login-confirm"}:  # 1290 sweep: persist a usable GitHub OAuth app secret; backend/apps/accounts/github_browser.py:32-38
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    with rollback_block():
        sign, provider_io = identity_provider(name, settings, device=device) if name in SOCIAL else (None, nullcontext())
        if name in {GITHUB_START, "social-github-browser-callback"}:  # 1290 sweep: start and callback use the same configured provider; backend/apps/accounts/views_github.py:56-65,87-93
            row = PlatformSocialAuthSettings.load()
            row.github_client_id = "d07-browser-client"
            row.set_github_client_secret("d07-provider-secret")
            row.save()
        if name == "auth-phone-login-confirm":
            configure_native_social(settings)
            sms = PlatformSmsSettings.load()
            sms.is_enabled, sms.provider = True, "twilio"
            sms.account_sid, sms.from_number = "AC_d07", "+15005550006"
            sms.set_auth_token("d07-sms-token")
            sms.save()
        with provider_io:
            for role in ROLE_CATALOG:
                cache.clear()
                with rollback_block():
                    actor = world.actors[role.slug]
                    actor = type(actor).objects.get(pk=actor.pk)
                    staff = role.slug != "member"
                    client = APIClient(**({} if device else {"HTTP_ORIGIN": ORIGIN}))
                    if name == "auth-login":
                        # 1290 sweep: submit this role's real password and require the documented MFA or session result; backend/apps/accounts/views_login.py:52-76
                        password = "D07 password login fixture 481!"
                        actor.set_password(password)
                        actor.save(update_fields=["password"])
                        response = send(client, op, body={"username": actor.username, "password": password})
                        assert_result(op, response, actor, staff=staff, extra=("surface",))
                    elif name == GITHUB_START:
                        github_browser_start(op, world.transports[role.slug]["browser"],
                                             world.transports[role.slug]["native"] if device else None)
                    elif name == "social-github-browser-callback":
                        github_login(op, actor, staff=staff, device=device)
                    elif name == "auth-phone-login-confirm":
                        phone_login(op, client, actor, staff=staff, device=device)
                    else:
                        social_login(op, client, actor, staff=staff, device=device, sign=sign)
                    transaction.set_rollback(True)
        transaction.set_rollback(True)
