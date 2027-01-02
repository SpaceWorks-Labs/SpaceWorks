from django.utils.translation import gettext
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauthentication import require_recent_reauth
from apps.integrations import outbound_names
from apps.audit import services as audit
from .notification_api_errors import REAUTH_403, errors
from apps.tenant_migration.gate_runtime import tenant_write
from .models_endpoints import ChannelConfiguration, WhatsAppTemplate
from .notification_api_access import channel_write_space, contract_space
from .notification_api_serializers import ChannelPageSerializer, ChannelPatchSerializer, ChannelSerializer
from .notification_enums import NotificationChannel
from .notification_resolution import policy_rows


class ChannelListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Notification contract"], summary="List notification channels", parameters=[OpenApiParameter("page", int)],
                   responses={200: ChannelPageSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = contract_space(request.user, makerspace_id, manager=True)
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(policy_rows(ChannelConfiguration, space).order_by("channel"), request, view=self)
        return paginator.get_paginated_response(ChannelSerializer(page, many=True).data)


class ChannelSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.request.method == "PATCH" and isinstance(self.request.data, dict) and self.request.data.get("install"):
            from .notification_slack_views import ChatUserThrottle
            throttles.append(ChatUserThrottle())  # the provider round trip, limited as the installation route is
        return throttles

    @extend_schema(tags=["Notification contract"], summary="Read a notification channel", responses={200: ChannelSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id, channel):
        space = contract_space(request.user, makerspace_id, manager=True)
        row = get_object_or_404(policy_rows(ChannelConfiguration, space), channel=channel)
        return Response(ChannelSerializer(row).data)

    @extend_schema(tags=["Notification contract"], summary="Update a notification channel", request=ChannelPatchSerializer,
                   description="Space Manager configuration. Credentials, provider, integration identity and addressed platform sender writes require recent session reauthentication. WhatsApp variables must use the reviewed event/audience projection, including feature-less legacy bindings; invalid keys return 400 unreviewed_projection on templates.variables. Approval is provider-owned; generation advances on credential, provider or identity replacement.",
                   responses={200: ChannelSerializer, **errors(400, 401, 403, 404, 409, 423, 429, 503, e403=REAUTH_403)})
    def patch(self, request, makerspace_id, channel):
        space = channel_write_space(request.user, makerspace_id)
        if channel not in NotificationChannel.values:
            raise ValidationError({"channel": gettext("Unknown channel.")})
        from .notification_configuration import configure, rotates_sender
        if rotates_sender(channel, request.data):
            require_recent_reauth(request)
        serializer = ChannelPatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if data != {"enabled": False}:  # switching a channel off needs no window
            outbound_names.require_window(request.user, space.pk)
        if data.pop("install", False):
            # line-web-03-r2 F9: verify with the provider before any write, then save settings, credentials
            # and identity below in configure's one transaction with one audit entry.
            from .notification_slack_http import ProviderFailure
            from .notification_slack_installation import verify_installation
            from .notification_slack_views import provider_error
            try:
                verify_installation(space, channel, data)
            except (ProviderFailure, KeyError, TypeError, ValueError, AttributeError):
                return provider_error()
        row = configure(space, request.user, channel, data)
        return Response(ChannelSerializer(row).data)
