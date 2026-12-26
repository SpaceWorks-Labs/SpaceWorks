"""'This wasn't me' (lane S-B). Token-only: no cookie or bearer is read, so the route is
CSRF-exempt by construction and a signed-in browser adds no authority to it. The one-time sign-in link
of decision 2244 has its own route: only that call sets a session, so only it is behind the IP rules.
Securing an account never is, so a person can always do it."""

from drf_spectacular.utils import OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import device_memory, security_not_me, security_sign_in_link
from apps.accounts.auth_cookies import assert_sign_in_origin, clear_refresh_cookies, set_refresh_cookies
from apps.accounts.schemas_auth import LoginResponseSerializer
from apps.accounts.serializers_mfa import MFAChallengeResponseSerializer
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.openapi_errors import errors


class NotMeRequestSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512, write_only=True,
                                  help_text="The value after `#token=` in the alert link.")
    preview = serializers.BooleanField(
        required=False, default=False,
        help_text="Only list what using the link would remove (`preview` and `removed`); changes nothing.")
    resend_link = serializers.BooleanField(
        required=False, default=False,
        help_text="Send the one-time sign-in link of an already used alert again (at most three in all).")


class SignInLinkRequestSerializer(serializers.Serializer):
    sign_in_token = serializers.CharField(
        max_length=128, write_only=True,
        help_text="The value after `#signin=` in the one-time sign-in link.")


class MfaResetContactSerializer(serializers.Serializer):
    name = serializers.CharField()
    slug = serializers.CharField()


class MfaResetContactsSerializer(serializers.Serializer):
    superadmin = serializers.BooleanField(help_text="The platform administrator can always reset two-step sign-in.")
    space_managers_of = MfaResetContactSerializer(
        many=True, help_text="Spaces whose Space Manager may reset it for this person (the MFA-reset rule).")


class NotMeRemovedSerializer(serializers.Serializer):
    phone = serializers.BooleanField()
    providers = serializers.ListField(child=serializers.CharField())
    authenticator = serializers.BooleanField()
    passkeys = serializers.IntegerField()
    recovery_codes = serializers.BooleanField()
    calendar_links = serializers.IntegerField(help_text="Calendar links made or renewed since the activity.")
    older_calendar_links = serializers.IntegerField(help_text="Calendar links made before the activity; they stay.")
    staff_invitations = serializers.IntegerField(help_text="Open staff invitations the person sent since the activity.")
    browser_alerts = serializers.IntegerField(help_text="Browsers that got this person's notifications.")


class NotMeResultSerializer(serializers.Serializer):
    signed_out = serializers.BooleanField()
    email_restored = serializers.BooleanField(
        allow_null=True, help_text="Set when the address was changed after this alert or by the change it is about: true when "
                                   "the old address is back, false when another account confirmed it by now (this "
                                   "account then has no address, and the one-time sign-in link goes to the old one).")
    password_reset_requested = serializers.BooleanField(
        help_text="A reset code was requested for the account email (sent unless recovery mail is off). False without an "
                  "address and for a disabled account: only the platform administrator can help then.")
    mfa_reset = MfaResetContactsSerializer()
    removed = NotMeRemovedSerializer(help_text="The sign-in methods this use removed from the account.")
    sign_in_link = serializers.ChoiceField(
        choices=["sent", "failed"], allow_null=True,
        help_text="Set where password sign-in is off and nothing else was left, or where the old address could not come "
                  "back: a one-time link was e-mailed.")
    deletion_pending = serializers.BooleanField(
        help_text="The account is waiting for deletion: the mail that was requested restores it.")
    linked_elsewhere = serializers.BooleanField(
        help_text="The account was linked to another one. Nothing was changed; the platform administrator can help.")
    closing_later = serializers.BooleanField(
        help_text="Something is in a space that refused the change: links and open invitations there no longer work, "
                  "and it is closed once the space allows it.")
    staff_to_review = serializers.BooleanField(
        help_text="Somebody holds a staff role through an invitation sent from the account since the activity. "
                  "Nothing was removed; the owner reviews them after signing in (`member/security-activity`).")
    check_spaces = serializers.BooleanField(
        help_text="The person has staff or organization authority and should check what was made in their spaces.")


class PreviewThrottle(ScopedRateThrottle):
    """Opening the page asks what would go; that must not use up the action's small limit."""

    def allow_request(self, request, view):
        data = request.data if isinstance(request.data, dict) else {}
        preview = data.get("preview") in (True, "true", "1", 1) and data.get("resend_link") in (None, False, "false")
        self.scope = "security_alert_preview" if preview else view.throttle_scope
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super(ScopedRateThrottle, self).allow_request(request, view)


class SecurityAlertNotMeView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PreviewThrottle]
    throttle_scope = "security_alert_action"

    @extend_schema(
        tags=["Auth"], auth=[], request=NotMeRequestSerializer,
        summary="Report a security alert as not you",
        description=(
            "Signs the account out everywhere, forgets every remembered device, turns the password off "
            "and requests a reset code to the account email. Unlinks every phone number and social sign-in, and "
            "removes authenticators, passkeys and recovery codes added since the earliest alert of the person "
            "that is still unused and unexpired; older second factors are kept. With `preview: true` it only "
            "answers `{preview, removed, sign_in_link, email_restored, deletion_pending, password_reset_requested}`, "
            "or `{preview, linked_elsewhere}` for an account that was linked to another one. "
            "Where password sign-in is off and no way in would "
            "be left, a one-time sign-in link (24 hours) is e-mailed (`auth/security-alerts/sign-in`). While it is "
            "unused, `resend_link: true` with the same token sends a new one, ending the last, and answers "
            "`{sign_in_link, can_resend}`; a preview of such a used alert answers `{preview, resend_link}`. "
            "The alert link works once; "
            "using any alert, or completing a password reset, expires every other alert. Refusals are "
            "`security_alert_used` (400)."),
        responses={200: NotMeResultSerializer,
                   400: OpenApiResponse(ErrorSerializer, description="`security_alert_used`."),
                   **errors(429)},
    )
    def post(self, request):
        serializer = NotMeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["resend_link"]:
            response = Response(security_not_me.resend_link(serializer.validated_data["token"]))
            response["Cache-Control"] = "no-store"
            return response
        if serializer.validated_data["preview"]:
            response = Response(security_not_me.preview(serializer.validated_data["token"], request))
            response["Cache-Control"] = "no-store"
            return response
        response = Response(security_not_me.use(serializer.validated_data["token"], request))
        # The browser that opened the link may hold this account's session: end it here too.
        clear_refresh_cookies(response, request=request)
        response["Cache-Control"] = "no-store"
        return response


class SecurityAlertSignInView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "security_sign_in_link"
    login_ip_guard = True  # it starts a session, like every other sign-in route

    @extend_schema(
        tags=["Auth"], auth=[], request=SignInLinkRequestSerializer, summary="Sign in with a one-time link",
        description="Spends the e-mailed link: a session, or a second-factor challenge. It works once, for "
                    "24 hours. Refusals are `security_alert_used` (400) and `ip_blocked`.",
        responses={200: PolymorphicProxySerializer(
                       component_name="SecuritySignInResult", resource_type_field_name=None,
                       serializers=[LoginResponseSerializer, MFAChallengeResponseSerializer]),
                   400: OpenApiResponse(ErrorSerializer, description="`security_alert_used`."),
                   **errors(403, 429)},
    )
    def post(self, request):
        serializer = SignInLinkRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assert_sign_in_origin(request)
        result = security_sign_in_link.redeem(serializer.validated_data["sign_in_token"], request)
        refresh = result.pop("refresh", None)
        response = Response(result)
        if refresh:
            set_refresh_cookies(response, refresh, request)
            device_memory.attach(response, request)
        response["Cache-Control"] = "no-store"
        return response
