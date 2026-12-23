"""Supabase Auth / Firebase Auth sign-in and linking (ledger decision 949).

`POST auth/social/hosted/<slug>/exchange` swaps a hosted-service token for a SpaceWorks member
session; `POST auth/social/hosted/<slug>/link` links it to the signed-in member and never signs
anyone in. Both mirror the ID-token routes (`views_social_login`, `views_social_identities`):
same switches, same one-time origin-bound nonce, same identity resolution, lockout guards, MFA
challenge, audit and cookie handling. What differs is the replay binding -- freshness plus a
single-use token ledger -- because neither service carries our nonce inside its token.
"""

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import audit_events, device_memory
from apps.accounts.auth_cookies import set_refresh_cookies
from apps.accounts.login_methods import provider_login_enabled, self_registration_enabled, social_login_enabled
from apps.accounts.login_risk import record_success
from apps.accounts.member_identity import member_login_allowed
from apps.accounts.models_oidc import provider_for_slug, provider_key
from apps.accounts.models_social import SocialIdentity, SocialSurface
from apps.accounts.serializers import user_payload
from apps.accounts.serializers_hosted_idp import HostedIdpExchangeSerializer, HostedIdpLinkSerializer
from apps.accounts.serializers_social import SocialIdentitySerializer
from apps.accounts.services_social_identity import (
    SocialResolutionError, resolve_social_identity, social_login_transaction,
)
from apps.accounts.services_social_login import issue_social_session, staff_challenge
from apps.accounts.social_hosted_idp import HostedTokenReplayed, spend_token, verify_hosted_token
from apps.accounts.social_jwt import SocialProviderUnavailable, SocialTokenError
from apps.accounts.social_link_browser import link_binding
from apps.accounts.social_nonces import SocialAuthUnavailable, SocialNonceRejected, consume_social_nonce
from apps.accounts.views_social_helpers import _audit_failure, _error
from apps.accounts.views_social_login import SOCIAL_LOGIN_RESULT
from apps.makerspaces.import_adoption import adopt_pending_memberships_for_user
from apps.openapi_errors import errors

TAGS = ["Social auth"]
EXCHANGE_DESCRIPTION = (
    "Exchange a Supabase Auth access token or Firebase Auth ID token for a member session. Needs a member "
    "web nonce for `oidc:<slug>` (burned on use, bound to this origin). The token must verify against the "
    "provider's public keys (Supabase RS256/ES256, Firebase RS256; HS256 and `none` are refused), be issued "
    "within 5 minutes, and is single-use: a replay is refused. Member-only and behind the `social` sign-in "
    "switch; an unverified email never auto-links (409 account_link_required). A person who must use two-step "
    "sign-in gets the MFA challenge shape instead of tokens."
)


def _hosted_row(slug):
    """The enabled hosted provider for this slug, or None (also when sign-in is switched off)."""
    key = provider_key(slug)
    row = provider_for_slug(slug)
    if row is None or not row.is_hosted or not social_login_enabled() or not provider_login_enabled(key):
        return None
    return row


def _verified(request, row, data):
    """Burn the browser nonce, then verify the token. Order matters: a bad token still spends the nonce."""
    consume_social_nonce(request, raw=data["nonce"], provider=row.provider_key, surface=SocialSurface.MEMBER,
                         delivery="web", client_platform="web")
    return verify_hosted_token(data["token"], provider_row=row, now=timezone.now())


def _meta(row, outcome, claims):
    return {"provider": row.provider_key, "kind": row.kind, "outcome": outcome,
            "subject_hash": audit_events.fingerprint(claims["sub"])}


class HostedIdpExchangeView(APIView):
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "social_login"

    @extend_schema(summary="Sign in with a hosted identity provider", tags=TAGS, auth=[], request=HostedIdpExchangeSerializer, description=EXCHANGE_DESCRIPTION,
                   responses={200: SOCIAL_LOGIN_RESULT, **errors(400, 401, 403, 404, 409, 429, 503)})
    def post(self, request, slug):
        serializer = HostedIdpExchangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        row = _hosted_row(slug)
        # Answered before the nonce is spent, so a refused attempt cannot burn it.
        if row is None or not member_login_allowed(row.provider_key, surface=SocialSurface.MEMBER):
            return _error("social_unavailable", 404)
        if data["surface"] != SocialSurface.MEMBER:
            return _error("social_invalid", 403)
        try:
            claims = _verified(request, row, data)
            with social_login_transaction(row.provider_key, claims) as spaces:
                spend_token(data["token"], provider_row=row, claims=claims)
                user, outcome = resolve_social_identity(
                    provider=row.provider_key, claims=claims, surface=SocialSurface.MEMBER,
                    allow_user_creation=self_registration_enabled(), allow_auto_link=claims["allow_auto_link"])
                adopt_pending_memberships_for_user(user, locked_space_ids=spaces)
                challenge = staff_challenge(request, user, delivery="web")
                tokens = None if challenge is not None else issue_social_session(
                    user, surface=SocialSurface.MEMBER, delivery="web", nonce_row=None)
        except SocialAuthUnavailable:
            return _error("social_unavailable", 404)
        except HostedTokenReplayed:
            _audit_failure(row.provider_key, "token_replayed", request)
            return _error("social_invalid", 401)
        except (SocialTokenError, SocialNonceRejected):
            _audit_failure(row.provider_key, "invalid", request)
            return _error("social_invalid", 401)
        except SocialProviderUnavailable:
            _audit_failure(row.provider_key, "provider_unavailable")
            return _error("social_unavailable", 503)
        except SocialResolutionError as exc:
            _audit_failure(row.provider_key, exc.code, request)
            return _error(exc.code, exc.status_code)
        audit_events.record_auth_event(user, "auth.hosted_idp_login", target=user, meta=_meta(row, outcome, claims))
        if challenge is not None:
            response = Response(challenge)
            response["Cache-Control"] = "no-store"
            return response
        record_success(request, user, method="social", web=True)
        response = Response({"access": tokens["access"], "outcome": outcome, "user": user_payload(
            user, request=request, session_authority=SocialSurface.MEMBER)})
        set_refresh_cookies(response, tokens["refresh"], request)
        device_memory.attach(response, request)
        return response


class HostedIdpLinkView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "social_link"

    @extend_schema(summary="Link a hosted identity provider", tags=TAGS, request=HostedIdpLinkSerializer, responses={
        200: SocialIdentitySerializer, **errors(400, 401, 403, 404, 409, 429, 503)},
        description="Link a Supabase Auth or Firebase Auth identity to the signed-in member (browser sessions "
                    "only; staff, device grants and sessionless tokens get 403). Same nonce, freshness and "
                    "single-use rules as the exchange; never signs anyone in. Needs recent reauthentication "
                    "(403 recent_reauth_required).")
    def post(self, request, slug):
        serializer = HostedIdpLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        row = _hosted_row(slug)
        if row is None:
            return _error("social_unavailable", 404)
        try:
            link_binding(request)
            claims = _verified(request, row, data)
            with transaction.atomic():
                spend_token(data["token"], provider_row=row, claims=claims)
                resolve_social_identity(provider=row.provider_key, claims=claims, surface=SocialSurface.MEMBER,
                                        explicit_user=request.user)
        except SocialAuthUnavailable:
            return _error("social_unavailable", 404)
        except (SocialTokenError, SocialNonceRejected) as exc:
            audit_events.record_auth_event(request.user, "auth.social_identity_link_failed", target=request.user,
                                           meta={"provider": row.provider_key, "reason": type(exc).__name__})
            return _error("social_invalid", 401)
        except SocialProviderUnavailable:
            return _error("social_unavailable", 503)
        except SocialResolutionError as exc:
            audit_events.record_auth_event(request.user, "auth.social_identity_link_failed", target=request.user,
                                           meta={"provider": row.provider_key, "reason": exc.code})
            return _error(exc.code, exc.status_code)
        identity = SocialIdentity.objects.get(user=request.user, provider=row.provider_key)
        audit_events.record_auth_event(request.user, "auth.hosted_idp_linked", target=request.user,
                                       meta=_meta(row, "linked", claims))
        return Response(SocialIdentitySerializer(identity).data)
