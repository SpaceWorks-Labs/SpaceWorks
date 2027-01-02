"""Chat OAuth callbacks and signed, acknowledge-only inbound endpoints."""
from django.utils.translation import gettext
import json

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.core import signing
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.integrations import outbound_names
from apps.accounts.reauthentication import require_recent_reauth
from apps.makerspaces.guards import SurfaceOff, require_module
from apps.makerspaces.servability import servable_queryset
from apps.space_controls.write_policy import enforcing_read_only
from .models_endpoints import ChannelConfiguration
from .notification_api_access import channel_write_space, require_positive_makerspace_id
from .notification_api_errors import REAUTH_403, errors
from .notification_slack_http import ProviderFailure
from .notification_slack_installation import (
    CallbackStatusSerializer, OAuthStartSerializer, InstallationStatusSerializer,
    OAuthCallbackSerializer, install_mattermost, install_discord,
)


class ChatAnonThrottle(AnonRateThrottle):
    rate = "60/min"
    scope = "notification_chat_callback"


class ChatUserThrottle(UserRateThrottle):
    rate = "20/hour"
    scope = "notification_chat_install"


def configuration(makerspace_id, channel):
    from apps.makerspaces.models import Makerspace
    require_positive_makerspace_id(makerspace_id)
    space = get_object_or_404(rbac.scope_notification_policy(servable_queryset(Makerspace.objects.all()),
                             makerspace_id=makerspace_id, field="pk"))
    require_module(space, "notifications")
    require_module(space, channel)
    return get_object_or_404(rbac.scope_notification_policy(ChannelConfiguration.objects.all(),
                            makerspace_id=space.pk), channel=channel, provider=channel)


def oauth_state_refusal():
    return ValidationError({"proof": gettext("Invalid or expired OAuth state.")})


def provider_error():
    return Response({"detail": gettext("Provider operation failed. Restart the connection."),
                     "code": "provider_error"}, status=400)


class ChatOAuthCallbackView(APIView):
    """The provider's browser return. Decision 1129(a): it authenticates through the signed, single-use ``state`` (bound to the
    installing actor, makerspace and configuration generation), never through an account session, and the surface is
    PROVIDER_ONLY (`accounts/route_exemptions.py`). A tampered, expired, consumed or other-space state is refused identically."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ChatAnonThrottle]
    channel = ""
    http_method_names = ["get", "post", "options"]

    @extend_schema(tags=["Chat notifications"], summary="Complete chat installation from the browser", auth=[], parameters=[OpenApiParameter("state", str, required=True),
        OpenApiParameter("code", str, required=True)],
        responses={200: CallbackStatusSerializer, **errors(400, 403, 429, 423, 503)})
    def get(self, request, makerspace_id):
        return self.complete(request, makerspace_id, request.query_params)

    @extend_schema(tags=["Chat notifications"], summary="Complete chat installation", auth=[], request=OAuthCallbackSerializer,
        responses={200: CallbackStatusSerializer, **errors(400, 403, 429, 423, 503)},
        description="Slack installation completion, authenticated by the signed state only. Personal OAuth uses the personal challenge verify route.")
    def post(self, request, makerspace_id):
        return self.complete(request, makerspace_id, request.data)

    def complete(self, request, makerspace_id, data):
        refusal = oauth_state_refusal()
        try:
            config = configuration(makerspace_id, self.channel)  # the module switch (SurfaceOff) answers first, per decision 673
        except Http404:
            raise refusal from None  # a missing space or configuration looks like any other bad state
        if (not hasattr(data, "get") or not isinstance(data.get("code"), str)
                or not isinstance(data.get("state"), str)
                or not 1 <= len(data["code"]) <= 2048 or not 1 <= len(data["state"]) <= 512):
            raise refusal  # the same refusal, so a malformed return tells nothing about the space
        try:
            if self.channel == "slack":
                from .notification_slack_oauth import SALT
                from .notification_slack_oauth import read_state
                value = signing.loads(data["state"], salt=SALT, max_age=600)
                if value.get("purpose") == "install":
                    read_state(config, data["state"], purpose="install")
                    from .notification_slack import complete_install
                    with enforcing_read_only():
                        complete_install(config, data)
                    return self.success()
            raise ValidationError({"proof": gettext("Complete personal linking through the authenticated challenge verify route.")})
        except (ProviderFailure, KeyError, TypeError, ValueError, AttributeError):
            return provider_error()
        except signing.BadSignature:
            raise refusal from None
        return self.success()

    def success(self):
        response = Response({"verified": True})
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response


def mattermost_token_valid(request, expected):
    """The shared token sits in the body, so an unreadable body is a wrong signature (decision 1119(c))."""
    from django.utils.crypto import constant_time_compare

    from apps.admin_api.request_parsing import readable_data

    data = readable_data(request)
    token = data.get("token") if hasattr(data, "get") else None
    if not isinstance(token, str) or not token or not expected:
        return False
    try:
        return constant_time_compare(expected, token)
    except UnicodeEncodeError:  # JSON can carry half a character, which no token has
        return False


class ChatInboundView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ChatAnonThrottle]
    channel = ""

    @staticmethod
    def refused():
        return Response({"code": "invalid_signature", "detail": gettext("The request signature is not valid.")}, status=403)

    @staticmethod
    def oversized_payload(request):
        if len(request.body) > 1024 * 1024:
            return Response({"code": "invalid_payload", "detail": gettext("The request body is not a valid payload.")}, status=400)
        return None

    @extend_schema(tags=["Chat notifications"], summary="Receive a chat provider callback", request=OpenApiTypes.OBJECT, auth=[], parameters=[
        OpenApiParameter("X-Slack-Request-Timestamp", str, OpenApiParameter.HEADER),
        OpenApiParameter("X-Slack-Signature", str, OpenApiParameter.HEADER),
        OpenApiParameter("X-Signature-Timestamp", str, OpenApiParameter.HEADER),
        OpenApiParameter("X-Signature-Ed25519", str, OpenApiParameter.HEADER)],
        responses={200: OpenApiTypes.OBJECT, **errors(400, 403, 429)},
        description="Acknowledge-only callback. Slack v0 HMAC, Mattermost shared token, or Discord Ed25519 required.")
    def post(self, request, makerspace_id):
        if (oversized := self.oversized_payload(request)) is not None:
            return oversized
        # Decision 1119(c): a missing space, a space without this channel and a wrong signature answer ONE refusal
        # (as the Meta routes do), so an anonymous caller cannot learn which makerspace ids have the channel configured.
        # The module switch (`SurfaceOff`, a DRF NotFound) still answers first, per decision 673; only "no such space / no such
        # configuration" and unreadable credentials fold into the signature refusal.
        try:
            config = configuration(makerspace_id, self.channel)
            creds = config.get_credentials()
        except SurfaceOff:
            raise
        except Exception:  # Http404 (no space or configuration) and unreadable credentials
            creds = None
        if creds is None:
            return self.refused()
        if self.channel == "slack":
            from .notification_slack import signed_request
            valid = signed_request(request, creds.get("signing_secret", ""))
        elif self.channel == "discord":
            from .notification_discord import signed_request
            valid = signed_request(request, creds.get("public_key", ""))
        else:
            valid = mattermost_token_valid(request, creds.get("webhook_token"))
        if not valid:
            return self.refused()
        # Slack and Discord payload parsing happens only after authenticity verification.
        try:
            data = json.loads(request.body) if self.channel == "discord" else request.data
            if not hasattr(data, "get"):
                raise ValueError()
        except (ValueError, UnicodeError):
            return Response({"code": "invalid_payload", "detail": gettext("The request body is not a valid payload.")}, status=400)
        if self.channel == "slack" and data.get("type") == "url_verification":
            return Response({"challenge": str(data.get("challenge", ""))[:512]})
        if self.channel == "discord":
            return Response({"type": 1} if data.get("type") == 1 else
                            {"type": 4, "data": {"content": "Acknowledged", "flags": 64}})
        return Response({"ok": True})


class SlackInstallStartView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ChatUserThrottle]

    @extend_schema(tags=["Chat notifications"], summary="Start Slack installation", request=None,
        responses={201: OAuthStartSerializer, **errors(400, 401, 403, 404, 429, 423, 503)})
    def post(self, request, makerspace_id):
        space = channel_write_space(request.user, makerspace_id)
        config = configuration(space.pk, "slack")  # the switches first: a channel that is off answers module_disabled
        outbound_names.require_window(request.user, space.pk)
        try:
            creds = config.get_credentials()
        except Exception:
            return provider_error()
        if not all(creds.get(key) for key in ("client_id", "client_secret", "signing_secret")):
            raise ValidationError({"channel": gettext("Configure Slack app credentials first.")})
        from .notification_slack_oauth import install_challenge, redirect_uri
        from .notification_slack import install_url
        redirect_uri("slack", config.makerspace_id, 1)
        challenge, code = install_challenge(request.user, config)
        response = Response({"connect_url": install_url(config, challenge, code),
                             "expires_at": challenge.expires_at}, status=201)
        response["Cache-Control"] = "no-store"
        return response


class ChatInstallationView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ChatUserThrottle]
    channel = ""
    serializer_class = None

    @extend_schema(tags=["Chat notifications"], summary="Save chat installation credentials", responses={200: InstallationStatusSerializer,
        **errors(400, 401, 403, 404, 429, 423, 503, e403=REAUTH_403)})
    def post(self, request, makerspace_id):
        space = channel_write_space(request.user, makerspace_id)
        # Every installation body carries bot/app secrets.
        require_recent_reauth(request)
        config = configuration(space.pk, self.channel)
        outbound_names.require_window(request.user, space.pk)
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            install = install_mattermost if self.channel == "mattermost" else install_discord
            config = install(config, request.user, serializer.validated_data)
        except (ProviderFailure, KeyError, TypeError, ValueError, AttributeError):
            return provider_error()
        return Response({"channel": self.channel, "generation": config.generation, "configured": True})
