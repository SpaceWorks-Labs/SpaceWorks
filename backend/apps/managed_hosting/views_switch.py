"""The superadmin's "Hosting other makerspaces" switch (#234).

Unlike the other managed-hosting routes this one answers while the feature is OFF, because it
is the control that turns it on. ``MANAGED_PLANS_ENABLED`` (legacy env preset), when set,
forces the answer and the switch is read-only. Turning it off hides the features and never
deletes plans, invoices or requests.
"""

from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.openapi_errors import errors

from .availability import hosting_enabled, hosting_switch_forced
from .models import PlatformHostingBillingSettings
from django.utils.translation import gettext


class HostingSwitchSerializer(serializers.Serializer):
    # Either field may be sent; at least one is required. `applications_open` is the "accept new hosting requests" switch.
    enabled = serializers.BooleanField(required=False)
    forced_by_environment = serializers.BooleanField(read_only=True)
    applications_open = serializers.BooleanField(required=False)
    applications_forced_by_environment = serializers.BooleanField(read_only=True)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(gettext("Send enabled, applications_open or both."))
        return attrs


def _payload():
    from apps.hosting_requests.availability import applications_open, environment_open
    return {"enabled": hosting_enabled(), "forced_by_environment": hosting_switch_forced(),
            "applications_open": applications_open(), "applications_forced_by_environment": not environment_open()}


class HostingSwitchView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=["Managed hosting"], summary="Read the Hosting-other-makerspaces switch",
                   responses={200: HostingSwitchSerializer, **errors(401, 403)})
    def get(self, request):
        return Response(_payload())

    @extend_schema(tags=["Managed hosting"], summary="Turn Hosting other makerspaces on or off",
                   request=HostingSwitchSerializer,
                   responses={200: HostingSwitchSerializer, **errors(400, 401, 403, 409)})
    def put(self, request):
        body = HostingSwitchSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        if "enabled" in data and hosting_switch_forced():
            raise serializers.ValidationError(
                {"enabled": gettext("This install sets MANAGED_PLANS_ENABLED, which overrides the switch.")})
        if "applications_open" in data:
            from apps.hosting_requests.availability import environment_open
            if not environment_open():
                raise serializers.ValidationError({"applications_open": gettext(
                    "This install sets HOSTING_APPLICATIONS_OPEN to false, which overrides the switch.")})
        with transaction.atomic():
            row = PlatformHostingBillingSettings.objects.select_for_update().get(pk=PlatformHostingBillingSettings.load().pk)
            if "enabled" in data:
                before = row.hosting_enabled
                row.hosting_enabled = data["enabled"]
                audit.record(request.user, "managed_hosting.hosting_switch_changed", makerspace=None, target=row,
                             meta={"from": before, "to": row.hosting_enabled})
            if "applications_open" in data:
                before = row.applications_open
                row.applications_open = data["applications_open"]
                audit.record(request.user, "managed_hosting.applications_switch_changed", makerspace=None, target=row,
                             meta={"from": before, "to": row.applications_open})
            row.updated_by = request.user
            row.save()
        if "enabled" in data and not data["enabled"]:
            from .hosting_type import hosting_active, release_all_hosting_read_only
            if not hosting_active():  # a platform domain keeps hosting on whatever the switch says
                release_all_hosting_read_only()
        return Response(_payload())
