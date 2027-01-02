from collections.abc import Mapping

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.login_methods import self_registration_enabled
from apps.accounts.member_identity import member_accounts_enabled
from apps.accounts.serializers_registration import (
    EmailVerificationConfirmSerializer,
    MemberSignUpSerializer,
)
from apps.accounts.services_registration import (
    ChallengeCooldown,
    confirm_challenge,
    issue_challenge,
    register_member,
)
from apps.accounts.throttles import (
    DoorRateThrottle,
    MemberSignUpEmailThrottle,
    MemberVerificationEmailThrottle,
)
from apps.accounts.constants import INVALID_VERIFICATION_CODE

GenericAckSerializer = inline_serializer(
    name="MemberVerificationAck", fields={"detail": serializers.CharField()}
)


class MemberSignUpView(APIView):
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [DoorRateThrottle, MemberSignUpEmailThrottle]
    throttle_scope = "member_sign_up"

    @extend_schema(
        summary="Create a member account",
        tags=["Auth"], auth=[], request=MemberSignUpSerializer,
        responses={
            200: GenericAckSerializer, 400: OpenApiResponse(description="Invalid details."),
            401: OpenApiResponse(description="Authentication failed."),
            403: OpenApiResponse(description="Permission denied."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request):
        data = request.data
        if isinstance(data, Mapping) and data.get("website"):
            return _generic_ack()
        # Two switches, two different questions: `accounts` says this deployment runs a
        # member-account ecosystem at all, `self_registration_enabled` says whether
        # people may create their own. Sign-up needs both.
        if not member_accounts_enabled() or not self_registration_enabled():
            # The same generic ack the honeypot returns. A distinct error here would
            # tell an unauthenticated caller how this deployment is configured, and the
            # endpoint's whole contract is that it never discloses anything.
            return _generic_ack()
        serializer = MemberSignUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        register_member(
            display_name=data["display_name"],
            email=data["email"],
            phone=data["phone"],
            password=data["password"],
            handle=data.get("handle", ""),
        )
        return _generic_ack()


class EmailVerificationResendView(APIView):
    permission_classes = [IsAuthenticated]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [ScopedRateThrottle, MemberVerificationEmailThrottle]
    throttle_scope = "email_verification_resend"

    @extend_schema(
        summary="Resend the email verification code",
        tags=["Auth"], request=None,
        responses={
            200: GenericAckSerializer, 400: OpenApiResponse(description="Invalid request."),
            401: OpenApiResponse(description="Authentication credentials were not provided."),
            403: OpenApiResponse(description="Permission denied."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request):
        if request.user.email_verified_at is None and request.user.email:
            try:
                issue_challenge(request.user)
            except ChallengeCooldown:
                pass
        return _generic_ack()


class EmailVerificationConfirmView(APIView):
    permission_classes = [IsAuthenticated]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_verification_confirm"

    @extend_schema(
        summary="Confirm my email address",
        tags=["Auth"], request=EmailVerificationConfirmSerializer,
        responses={
            200: GenericAckSerializer, 400: OpenApiResponse(description=INVALID_VERIFICATION_CODE),
            401: OpenApiResponse(description="Authentication credentials were not provided."),
            403: OpenApiResponse(description="Permission denied."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request):
        serializer = EmailVerificationConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            raise serializers.ValidationError({"detail": INVALID_VERIFICATION_CODE})
        confirm_challenge(request.user, **serializer.validated_data)
        return Response({"detail": gettext("Email verified.")})


def _generic_ack():
    return Response({"detail": gettext("If the details are valid, a verification email has been sent.")})
