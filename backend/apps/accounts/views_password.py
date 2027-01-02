"""Password change and anonymous account-recovery endpoints."""

from django.utils.translation import gettext, gettext_lazy
from collections.abc import Mapping

from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from drf_spectacular.utils import (
    OpenApiResponse,
    PolymorphicProxySerializer,
    extend_schema,
)
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import device_memory, security_alerts
from apps.accounts.models import User
from apps.accounts.password_breach import error_body
from apps.accounts.principal_guards import is_anonymous_requester
from apps.accounts.password_reset_crypto import normalize_email
from apps.accounts.password_reset_context import recovery_origin
from apps.accounts.secret_guess import SecretGuessThrottle, step_up_failed
from apps.accounts.staff_identity import is_person, person_q
from apps.accounts.serializers_password_reset import (
    AccountLinkPasswordConfirmSerializer,
    ChangePasswordResponseSerializer,
    ChangePasswordSerializer,
    ForgotPasswordRequestSerializer,
    LegacyResetPasswordConfirmSerializer,
    OtpResetPasswordConfirmSerializer,
    PasswordResetAcknowledgementSerializer,
    PasswordResetFailureSerializer,
    PasswordUpdatedSerializer,
    PasswordValidationFailureSerializer,
    RecoveryUnavailableSerializer,
    ResetPasswordConfirmSerializer,
)
from apps.accounts.services_password_reset import (
    PasswordResetCooldown,
    confirm_password_reset,
    request_password_reset,
    validate_recovery_password,
)
from apps.accounts.services_password_reset_confirmation import (
    alert_reset, recovery_password_error,
)
from apps.accounts.credential_locks import lock_credentials
from apps.accounts.credential_revocation import revoke_sessions_only
from apps.accounts.throttles import (
    DoorRateThrottle,
    PasswordResetConfirmEmailThrottle,
    PasswordResetEmailThrottle,
)
from apps.accounts.views_reauthentication import ReauthenticationThrottle
from apps.audit import services as audit
from apps.integrations.email import email_enabled
from apps.accounts.constants import INVALID_VERIFICATION_CODE


CONFIRM_REQUEST_SCHEMA = PolymorphicProxySerializer(
    component_name="ResetPasswordConfirmRequest",
    serializers=[
        OtpResetPasswordConfirmSerializer,
        LegacyResetPasswordConfirmSerializer,
        AccountLinkPasswordConfirmSerializer,
    ],
    resource_type_field_name=None,
)
CONFIRM_ERROR_SCHEMA = PolymorphicProxySerializer(
    component_name="ResetPasswordConfirmError",
    serializers=[
        PasswordResetFailureSerializer,
        PasswordValidationFailureSerializer,
    ],
    resource_type_field_name=None,
)

GENERIC_ACKNOWLEDGEMENT = {
    "detail": gettext_lazy("If an account exists for that email, a reset link has been sent.")
}
RECOVERY_UNAVAILABLE = {
    "detail": gettext_lazy("Password recovery is unavailable. Contact your makerspace staff."),
    "code": "recovery_unavailable",
}


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ReauthenticationThrottle, SecretGuessThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Change current user's password",
        request=ChangePasswordSerializer,
        responses={
            200: ChangePasswordResponseSerializer,
            400: OpenApiResponse(description="Password validation failed."),
            401: OpenApiResponse(description="Authentication credentials were not provided."),
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        current_password = serializer.validated_data["current_password"]
        new_password = serializer.validated_data["new_password"]
        user = request.user

        if (
            user.is_walk_in
            or is_anonymous_requester(user)
            or not user.check_password(current_password)
        ):
            step_up_failed(request, user)
            raise serializers.ValidationError(
                {"current_password": gettext("Current password is incorrect.")}
            )
        if new_password == current_password:
            raise serializers.ValidationError(
                {"new_password": gettext("New password must be different from the current password.")}
            )
        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(error_body("new_password", exc)) from exc

        current_device = device_memory.lookup(request, user)  # S-B: the device that made the change stays
        with transaction.atomic():
            revoke_sessions_only(user, reason="account.password_changed", actor=user)
            # The strength the revocation above already holds: a second, stronger lock could deadlock.
            locked = User.objects.select_for_update(no_key=True).get(pk=user.pk)
            if (
                locked.is_walk_in
                or is_anonymous_requester(locked)
                or not locked.check_password(current_password)
            ):
                raise serializers.ValidationError(
                    {"current_password": gettext("Current password is incorrect.")}
                )
            locked.set_password(new_password)
            locked.must_change_password = False
            locked.save(update_fields=["password", "must_change_password"])
            audit.record(locked, "user.password_changed", target=locked)
            device_memory.restore(current_device)
            security_alerts.password_changed(locked)
        return Response({"detail": gettext("Password updated.")})


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [DoorRateThrottle, PasswordResetEmailThrottle]
    throttle_scope = "password_reset_request"

    @extend_schema(
        tags=["Auth"],
        summary="Request a context-bound emailed recovery proof",
        description="Select person (default) or platform; there is no staff context any more (one account per person). Unknown and unavailable accounts receive the same acknowledgement. Platform recovery requires a trusted platform origin and Platform Email. Eligible archived people receive a single-use, 24-hour restore link instead of a reset code.",
        auth=[],
        request=ForgotPasswordRequestSerializer,
        responses={
            200: PasswordResetAcknowledgementSerializer,
            400: OpenApiResponse(description="Invalid request."),
            429: OpenApiResponse(description="Request throttled."),
            503: RecoveryUnavailableSerializer,
        },
    )
    def post(self, request, *args, **kwargs):
        # This deployment-level gate deliberately precedes payload validation and every
        # envelope write. It reveals only the same mail capability
        # already published by /api/v1/config.
        payload = request.data if isinstance(request.data, Mapping) else {}
        context = payload.get("context", "person")
        # A non-string context is unhashable: let the serializer answer 400, never a 500.
        if isinstance(context, str) and context in {"person", "member"} and not email_enabled():
            return Response(
                RECOVERY_UNAVAILABLE, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        serializer = ForgotPasswordRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            request_password_reset(**serializer.validated_data, origin=recovery_origin(request))
        except PasswordResetCooldown:
            # A per-account 429 would turn the resend budget into an enumeration oracle.
            pass
        return Response(GENERIC_ACKNOWLEDGEMENT)


class ResetPasswordConfirmView(APIView):
    permission_classes = [AllowAny]
    login_ip_guard = True  # S-C: platform IP rules, automatic blocks, Turnstile
    throttle_classes = [DoorRateThrottle, PasswordResetConfirmEmailThrottle]
    throttle_scope = "password_reset_confirm"

    @extend_schema(
        tags=["Auth"],
        summary="Confirm a context-bound OTP (legacy UID/token links are member-only)",
        description="`account_link` + `new_password`: a walk-in's link from the desk (decision 2136) sets the first "
                    "password and makes the person record an account; 400 `account_link_invalid` when used, replaced or expired, "
                    "`account_link_address_taken` when the address has an account by now, `account_link_password_off` "
                    "while password sign-in is off.",
        auth=[],
        request=CONFIRM_REQUEST_SCHEMA,
        responses={
            200: PasswordUpdatedSerializer,
            400: CONFIRM_ERROR_SCHEMA,
            429: OpenApiResponse(description="Request throttled."),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = ResetPasswordConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["method"] == "account_link":
            from apps.accounts.walk_in_account_link import redeem
            redeem(data["account_link"], data["new_password"])  # decision 2136: a walk-in's link from the desk
        elif data["method"] == "otp":
            confirm_password_reset(
                data["email"], data["code"], data["new_password"],
                context=data["context"], origin=recovery_origin(request)
            )
        else:
            # Removal condition: last time old links could be issued +
            # PASSWORD_RESET_TIMEOUT. A release count is not a safe clock.
            _confirm_legacy_link(data["uid"], data["token"], data["new_password"])
        return Response({"detail": gettext("Password updated.")})


def _confirm_legacy_link(uid, token, new_password):
    failure = None
    password_failure = None
    try:
        user_pk = force_str(urlsafe_base64_decode(uid))
        user = User.objects.filter(person_q(), pk=user_pk).first()
    except (ValueError, TypeError, OverflowError):
        user = None
    verified_email = _verified_legacy_email(user, token)
    if verified_email is None:
        raise _generic_confirmation_failure()

    with transaction.atomic():
        try:
            locked = lock_credentials(user, no_key=True)
        except User.DoesNotExist:
            locked = None
        if _verified_legacy_email(locked, token, expected_email=verified_email) is None:
            failure = _generic_confirmation_failure()
        else:
            try:
                validate_recovery_password(new_password, locked)
            except DjangoValidationError as exc:
                password_failure = serializers.ValidationError(recovery_password_error(exc))
            else:
                locked.set_password(new_password)
                locked.must_change_password = False
                locked.save(update_fields=["password", "must_change_password"])
                revoke_sessions_only(locked, reason="member.password_reset", actor=locked)
                audit.record(
                    locked,
                    "user.password_reset_via_email",
                    target=locked,
                    meta={"method": "link"},
                )
                alert_reset(locked)

    if failure is not None:
        raise failure
    if password_failure is not None:
        raise password_failure


def _verified_legacy_email(user, token, *, expected_email=None):
    if not (
        user
        and is_person(user)
        and user.is_active
        and user.access_status == User.AccessStatus.ACTIVE
        and not user.is_walk_in
        and user.deletion_requested_at is None
        and not is_anonymous_requester(user)
    ):
        return None
    try:
        normalized = normalize_email(user.email)
    except ValueError:
        return None
    if expected_email is not None and normalized != expected_email:
        return None
    return normalized if default_token_generator.check_token(user, token) else None


def _generic_confirmation_failure():
    return serializers.ValidationError({"detail": INVALID_VERIFICATION_CODE})
