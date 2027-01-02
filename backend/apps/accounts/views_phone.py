"""Phone OTP endpoints: sign in with a number, and link one to your account.

Every response on the login path is deliberately uniform -- see services_phone for
the enumeration reasoning. The only status that distinguishes anything is 404 when
SMS is not configured at all, which is deployment state, not account state.
"""

from django.utils.translation import gettext, gettext_lazy
from drf_spectacular.utils import OpenApiResponse, extend_schema, PolymorphicProxySerializer
from apps.accounts.serializers_mfa import MFAChallengeResponseSerializer, MFACompletedSerializer
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import audit_events, device_memory
from apps.accounts.login_risk import record_success
from apps.openapi_errors import errors
from config.throttles import (
    DeploymentAnonRateThrottle, DeploymentDeviceRateThrottle, DeploymentUserRateThrottle,
)
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.accounts.auth_cookies import assert_sign_in_origin, set_refresh_cookies
from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.reauthentication import require_phone_step_up
from apps.accounts.serializers import user_payload
from apps.accounts.serializers_attestation import ATTESTATION_DESCRIPTION
from apps.accounts.serializers_device import DeviceTokenResponseSerializer
from apps.accounts.serializers_phone import (
    PhoneConfirmSerializer,
    PhoneLoginConfirmSerializer,
    PhoneLoginStartSerializer,
    PhoneStartResponseSerializer,
    PhoneStartSerializer,
    PhoneStatusSerializer,
)
from apps.accounts.services_phone import (
    GENERIC_START_ACK,
    ChallengeCooldown,
    SmsUnavailable,
    confirm_link,
    confirm_login,
    start_link,
    start_login,
)
from apps.accounts.throttles import (
    PhoneConfirmNumberThrottle,
    PhoneLinkIPThrottle, PhoneLoginConfirmThrottle, PhoneOtpNumberThrottle, PhoneOtpRequestThrottle,
    reserve_link_budget, settle_link_budget,
)

# A view's own list replaces the deployment baselines, so the link routes name them again.
BASELINES = [DeploymentDeviceRateThrottle, DeploymentUserRateThrottle, DeploymentAnonRateThrottle]
STEP_UP = "recent_reauth_required: confirm your identity first."
SMS_UNAVAILABLE = {"detail": gettext_lazy("Phone sign-in is not available on this deployment.")}


def _phone_login_available():
    """Phone sign-in needs both the member ecosystem and its own method switch.

    Phone sign-in is a MEMBER credential, so it goes with the member ecosystem.

    Answered before the number is even parsed. The response is the same 404 an
    unconfigured deployment returns, and deliberately so: both are deployment state, not
    account state, and the enumeration contract this endpoint keeps is about not
    disclosing whether a *number* is known -- never about hiding how the box is set up.
    """
    from apps.accounts.login_methods import phone_login_enabled
    from apps.accounts.member_identity import member_login_allowed

    return member_login_allowed() and phone_login_enabled()


class PhoneLoginStartView(APIView):
    """Request a login code for an already-verified number."""

    # Anonymous without a header; a presented claim token must still be evaluated by
    # the Refused route policy before this endpoint can mint another credential.
    authentication_classes = [SpaceWorksJWTAuthentication]
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [PhoneOtpRequestThrottle, PhoneOtpNumberThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Request a phone sign-in code",
        description="Archived phone-only accounts receive a restore OTP instead of a login OTP, redeemable at account/restore/phone. Device delivery binds the OTP to an approved attestation challenge and matching ios/android client_platform. Unknown numbers, invalid challenges and cooldowns receive the same acknowledgement.",
        auth=[],
        request=PhoneLoginStartSerializer,
        responses={
            200: PhoneStartResponseSerializer,
            400: OpenApiResponse(description="Invalid request."),
            404: OpenApiResponse(description="Phone sign-in is not configured."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request):
        if not _phone_login_available():
            return Response(SMS_UNAVAILABLE, status=status.HTTP_404_NOT_FOUND)
        serializer = PhoneLoginStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sends = []
        try:
            data = serializer.validated_data
            native = {"delivery": "device", "client_platform": data["client_platform"],
                      "challenge": data.get("challenge")} if data["delivery"] == "device" else {}
            start_login(data["phone"], later=sends.append, **native)
        except SmsUnavailable:
            return Response(SMS_UNAVAILABLE, status=status.HTTP_404_NOT_FOUND)
        # Always the same body, always 200 -- whether the number is unknown, malformed,
        # suspended, or on cooldown. The text goes out once the answer is written: waiting for
        # the SMS provider here would tell a known number by its slow reply (P2-F15).
        response = Response({"detail": GENERIC_START_ACK})
        response._resource_closers.extend(sends)
        return response


class PhoneLoginConfirmView(APIView):
    """Exchange a valid code for a MEMBER session. Never mints a staff session."""

    authentication_classes = [SpaceWorksJWTAuthentication]
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [PhoneLoginConfirmThrottle, PhoneConfirmNumberThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Sign in with a phone code",
        description="Device delivery creates a new member-only grant, or returns an MFA challenge when required, without setting cookies. Superadmins receive device_superadmin_not_supported (403). Rejected or consumed device challenges return phone_device_restart_required (409). " + ATTESTATION_DESCRIPTION,
        auth=[],
        request=PhoneLoginConfirmSerializer,
        responses={
            200: PolymorphicProxySerializer(component_name="PhoneLoginResult", serializers=[MFACompletedSerializer, MFAChallengeResponseSerializer, DeviceTokenResponseSerializer], resource_type_field_name=None),
            401: OpenApiResponse(description="The first-factor account is no longer available."),
            400: OpenApiResponse(description="Invalid or expired code."),
            403: OpenApiResponse(ErrorSerializer, description="device_superadmin_not_supported: superadmins cannot create grants."),
            404: OpenApiResponse(description="Phone sign-in is not configured."),
            409: OpenApiResponse(ErrorSerializer, description="phone_device_restart_required: restart with new one-time inputs."),
            429: OpenApiResponse(description="Request throttled."),
            503: OpenApiResponse(ErrorSerializer, description="attestation_unavailable or authentication write boundary unavailable."),
        },
    )
    def post(self, request):
        # Re-checked here, not just on start: a code issued before the module was
        # switched off must not still mint a session after it.
        if not _phone_login_available():
            return Response(SMS_UNAVAILABLE, status=status.HTTP_404_NOT_FOUND)
        serializer = PhoneLoginConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["delivery"] == "device":
            from apps.accounts.services_phone_device import complete_phone_device_login

            response = Response(complete_phone_device_login(request, data))
            response["Cache-Control"] = "no-store"
            return response
        assert_sign_in_origin(request)
        user = confirm_login(data["phone"], data["code"])
        from apps.backup.recovery import assert_token_issuance_allowed

        assert_token_issuance_allowed(user)

        from apps.accounts.tokens import SpaceWorksRefreshToken

        from apps.accounts.mfa_policy import needs_challenge
        from apps.accounts.mfa_challenges import start
        from apps.accounts.mfa_sessions import context
        if needs_challenge(user):
            response = Response(start(user, context=context(request, surface="member", login_method="phone")))
            response["Cache-Control"] = "no-store"
            return response
        refresh = SpaceWorksRefreshToken.for_user(user)
        # Hardcoded "member", never derived from the request. An SMS code is the weakest
        # factor here (SIM swap, number recycling) and staff surfaces reject this claim.
        refresh["surface"] = "member"
        audit_events.record_auth_event(
            user,
            "auth.phone_login_succeeded",
            target=user,
            meta={"phone_hash": audit_events.fingerprint(user.phone_e164)},
        )
        response = Response(
            {
                "access": str(refresh.access_token),
                "surface": "member",
                "user": user_payload(user, request=request, session_authority="member"),
            }
        )
        set_refresh_cookies(response, str(refresh), request)
        # S-B: a phone code is not stepped up (Q4) but the device is remembered.
        record_success(request, user, method="phone", web=True)
        device_memory.attach(response, request)
        return response


class PhoneLinkStartView(APIView):
    """Send a code to a number the caller wants to attach to their own account."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [*BASELINES, PhoneLinkIPThrottle, PhoneOtpNumberThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Request a code to link a phone number",
        request=PhoneStartSerializer,
        responses={
            200: PhoneStartResponseSerializer, **errors(403, e403=STEP_UP),
            400: OpenApiResponse(description="Invalid or already-linked number."),
            404: OpenApiResponse(description="Phone sign-in is not configured."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request):
        serializer = PhoneStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        require_phone_step_up(request)
        budget, challenge = reserve_link_budget(request), None  # after every other refusal
        try:
            challenge = start_link(request.user, serializer.validated_data["phone"])
        except SmsUnavailable:
            return Response(SMS_UNAVAILABLE, status=status.HTTP_404_NOT_FOUND)
        except ChallengeCooldown:
            return Response({"detail": gettext("A code was just sent. Try again in a minute.")},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        finally:
            settle_link_budget(budget, challenge)
        return Response({"detail": gettext("Verification code sent.")})


class PhoneLinkConfirmView(APIView):
    """Attach the verified number to the caller's account."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [*BASELINES, PhoneConfirmNumberThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Confirm and link a phone number",
        request=PhoneConfirmSerializer,
        responses={
            200: PhoneStatusSerializer, **errors(403, e403=STEP_UP),
            400: OpenApiResponse(description="Invalid or expired code."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request):
        serializer = PhoneConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        require_phone_step_up(request)
        user = confirm_link(request.user, data["phone"], data["code"])
        return Response({"phone_e164": user.phone_e164, "verified": True})


class PhoneUnlinkView(APIView):
    """Detach the number, unless it is the person's last way in (409 ``last_credential``).

    A phone-only member (no password, provider or passkey) would otherwise sign themselves out
    for good. A walk-in record is exempt: staff can always hand it a fresh claim code.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None,
        tags=["Auth"],
        summary="Unlink the phone number",
        responses={200: PhoneStatusSerializer, **errors(401, 403, 409, e403=STEP_UP)},
    )
    def delete(self, request):
        from django.db import transaction

        from apps.accounts.credential_inventory import would_strand
        from apps.accounts.models import User

        require_phone_step_up(request)
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if user.phone_e164 and not user.is_walk_in and would_strand(user, drop_phone=True):
                return Response({"detail": gettext("This number is your only way to sign in. Add a password, "
                                                   "a sign-in provider or a passkey first."),
                                 "code": "last_credential"}, status=status.HTTP_409_CONFLICT)
            self._unlink(user)
        return Response({"phone_e164": "", "verified": False})

    @staticmethod
    def _unlink(user):
        if user.phone_e164:
            audit_events.record_auth_event(
                user,
                "member.phone_unlinked",
                target=user,
                meta={"phone_hash": audit_events.fingerprint(user.phone_e164)},
            )
            user.phone_e164 = ""
            # save() clears phone_verified_at via the model hook, but name it explicitly
            # so update_fields cannot drop the write.
            user.phone_verified_at = None
            user.save(update_fields=["phone_e164", "phone_verified_at"])
