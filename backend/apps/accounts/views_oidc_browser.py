import logging

from django.conf import settings
from django.utils.translation import gettext

logger = logging.getLogger(__name__)
from apps.openapi_errors import errors
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import audit_events, device_memory
from apps.accounts.login_risk import record_success
from apps.accounts.auth_cookies import set_refresh_cookies
from apps.accounts.login_methods import self_registration_enabled, social_login_enabled
from apps.accounts.models_oidc import redirect_provider_for_slug, slug_from_provider_key
from apps.accounts.models_social import SocialSurface
from apps.accounts.oidc_browser_attempts import (
    OidcAttemptRejected,
    consume_attempt,
    start_attempt,
)
from apps.accounts.oidc_browser_http import (
    OidcProviderUnavailable,
    OidcTokenRejected,
    discover,
    exchange_code,
)
from apps.accounts.oidc_browser_resolution import resolve_browser_identity
from apps.accounts.serializers import user_payload
from apps.accounts.serializers_oidc_browser import (
    OidcBrowserCallbackSerializer,
    OidcBrowserLoginResponseSerializer,
    OidcBrowserStartResponseSerializer,
    OidcBrowserStartSerializer,
)
from apps.accounts.services_social_identity import SocialResolutionError
from apps.accounts.services_social_login import assert_staff_authority, issue_social_session, social_audit_meta
from apps.accounts.social_jwt import SocialProviderUnavailable, SocialTokenError
from apps.accounts.social_oidc import verify_oidc_token
from apps.hardware_requests.exceptions import ErrorSerializer


def _error(code, status_code):
    messages = {
        "social_unavailable": gettext("Social sign-in is unavailable."),
        "social_invalid": gettext("Social sign-in could not be verified."),
        "identity_conflict": gettext("That identity belongs to another account."),
        "provider_already_linked": gettext("A different identity from that provider is already linked."),
        "account_link_required": gettext("This provider does not allow automatic account linking."),
        "registration_disabled": gettext("Account registration is not available."),
        "staff_access_required": gettext("Staff access is required."),
    }
    return Response(
        {"detail": messages.get(code, messages["social_invalid"]), "code": code},
        status=status_code,
    )


class OidcBrowserStartView(APIView):
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "social_nonce"

    @extend_schema(
        summary="Start single sign-on",
        tags=["Social auth"],
        auth=[],
        request=OidcBrowserStartSerializer,
        responses={
            200: OidcBrowserStartResponseSerializer,
            400: OpenApiResponse(ErrorSerializer),
            403: OpenApiResponse(ErrorSerializer),
            404: OpenApiResponse(ErrorSerializer),
            503: OpenApiResponse(ErrorSerializer),
            **errors(429),
        },
    )
    def post(self, request, slug):
        serializer = OidcBrowserStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider = redirect_provider_for_slug(slug)
        if provider is None or not social_login_enabled():
            return _error("social_unavailable", 404)
        try:
            document = discover(provider)
            started = start_attempt(request, provider, document, **serializer.validated_data)
        except OidcAttemptRejected:
            return _error("social_invalid", 403)
        except OidcProviderUnavailable:
            logger.warning("oidc_discovery_failed", extra={
                "provider_id": provider.pk, "error_code": "social_unavailable"})
            return _error("social_unavailable", 503)
        return Response(
            {
                "authorization_url": started.authorization_url,
                "state": started.state,
                "nonce": started.nonce,
                "expires_in": settings.OIDC_ATTEMPT_TTL_SECONDS,
            }
        )


class OidcBrowserCallbackView(APIView):
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "social_login"

    @extend_schema(
        summary="Finish single sign-on",
        tags=["Social auth"],
        auth=[],
        request=OidcBrowserCallbackSerializer,
        responses={
            200: OidcBrowserLoginResponseSerializer,
            400: OpenApiResponse(ErrorSerializer),
            401: OpenApiResponse(ErrorSerializer),
            403: OpenApiResponse(ErrorSerializer),
            409: OpenApiResponse(ErrorSerializer),
            503: OpenApiResponse(ErrorSerializer),
            **errors(429),
        },
    )
    def post(self, request):
        serializer = OidcBrowserCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        attempt = None
        try:
            attempt = consume_attempt(request, state=data["state"], nonce=data["nonce"])
            slug = slug_from_provider_key(attempt.provider)
            provider = redirect_provider_for_slug(slug) if slug is not None else None
            if provider is None or not social_login_enabled():
                raise OidcProviderUnavailable()
            document = discover(provider)
            raw_token = exchange_code(
                provider,
                document,
                code=data["code"],
                redirect_uri=attempt.redirect_uri,
                code_verifier=attempt.code_verifier,
            )
            claims = verify_oidc_token(raw_token, nonce=data["nonce"], provider_row=provider)
            user, outcome = resolve_browser_identity(
                attempt,
                claims,
                allow_user_creation=self_registration_enabled(),
                staff_validator=(lambda user: assert_staff_authority(user, request))
                if attempt.surface == SocialSurface.STAFF else None,
            )
            from apps.accounts.mfa_policy import needs_challenge
            from apps.accounts.mfa_challenges import start
            from apps.accounts.mfa_sessions import context
            if needs_challenge(user):
                response = Response(start(user, context=context(
                    request, surface=attempt.surface, login_method="social",
                )))
                response["Cache-Control"] = "no-store"
                return response
            tokens = issue_social_session(
                user,
                surface=attempt.surface,
                delivery="web",
                nonce_row=attempt,
            )
        except OidcAttemptRejected:
            return _error("social_invalid", 401)
        except OidcTokenRejected:
            _audit_failure(attempt, "token_rejected", request)
            return _error("social_invalid", 401)
        except (OidcProviderUnavailable, SocialProviderUnavailable):
            _audit_failure(attempt, "provider_unavailable")
            return _error("social_unavailable", 503)
        except SocialTokenError:
            _audit_failure(attempt, "invalid_token", request)
            return _error("social_invalid", 401)
        except SocialResolutionError as exc:
            _audit_failure(attempt, exc.code, request)
            return _error(exc.code, exc.status_code)
        audit_events.record_auth_event(
            user,
            "auth.social_login_succeeded",
            target=user,
            meta=social_audit_meta(attempt.provider, outcome, claims["sub"]),
        )
        response = Response(
            {
                "access": tokens["access"],
                "user": user_payload(user, request=request, session_authority=attempt.surface),
                "outcome": outcome,
                **({"next": attempt.next_path} if attempt.next_path else {}),
            }
        )
        set_refresh_cookies(response, tokens["refresh"], request)
        record_success(request, user, method="social", web=True)  # Q4: recorded, never stepped up
        device_memory.attach(response, request)
        return response


def _audit_failure(attempt, reason, request=None):
    audit_events.record_auth_event(
        None,
        "auth.social_login_failed",
        meta={
            "provider": getattr(attempt, "provider", ""),
            "reason": reason,
        },
    )
    if request is not None:  # S-B: feeds the failure counters
        from apps.accounts.security_signals import send_login_refused
        send_login_refused(request, "", f"social_{reason}")
