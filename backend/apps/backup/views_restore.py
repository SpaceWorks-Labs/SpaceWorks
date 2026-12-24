from collections.abc import Mapping

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.backup.key_copies import confirm_key_copy
from apps.backup.models import PlatformBackupSettings, RestoreOperation
from apps.backup.restore_services import decide_restore, request_restore
from apps.backup.serializers import (
    PlatformBackupSettingsSerializer,
    RestoreCreateSerializer,
    RestoreDecisionSerializer,
    RestoreOperationSerializer,
)
from apps.backup.views_common import (
    AUTH_ERRORS, NOT_FOUND, REAUTH_ERRORS, VALIDATION_ERROR, RecentRecoveryReauthentication,
)


class PlatformBackupSettingsView(APIView):
    # Lowering retention makes the pruner delete archives sooner, so a change is a recovery write
    # and needs a fresh proof like the others (decision 2159); reading stays without one.
    permission_classes = [IsActiveSuperAdmin, RecentRecoveryReauthentication]

    @extend_schema(tags=["Backup"], summary="Get deployment backup settings", responses={200: PlatformBackupSettingsSerializer, **AUTH_ERRORS})
    def get(self, request):
        return Response(PlatformBackupSettingsSerializer(PlatformBackupSettings.load()).data)

    @extend_schema(tags=["Backup"], summary="Update deployment backup settings", request=PlatformBackupSettingsSerializer, responses={200: PlatformBackupSettingsSerializer, 409: OpenApiResponse(description="Managed deployment schedules are unavailable."), 400: VALIDATION_ERROR, **REAUTH_ERRORS})
    @transaction.atomic
    def patch(self, request):
        from .cloud_operations import require_host
        # Confirming the key copy changes no schedule, so provider-run hosting may do it too.
        if not isinstance(request.data, Mapping) or set(request.data) != {"confirm_key_copy"}:
            require_host("deployment_backup_requires_host_supervisor")
        row = PlatformBackupSettings.objects.select_for_update().get(pk=PlatformBackupSettings.load().pk)
        serializer = PlatformBackupSettingsSerializer(row, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if "confirm_key_copy" in serializer.validated_data:
            if serializer.validated_data["confirm_key_copy"]:
                confirm_key_copy(request.user, row)
            return Response(PlatformBackupSettingsSerializer(row).data)
        before = {field: getattr(row, field) for field in serializer.validated_data}
        if before == serializer.validated_data:
            return Response(PlatformBackupSettingsSerializer(row).data)
        row = serializer.save()
        audit.record(request.user, "backup.settings_updated", target=row, meta={
            "before": before, "after": dict(serializer.validated_data),
        })
        return Response(PlatformBackupSettingsSerializer(row).data)


class RestoreOperationListCreateView(APIView):
    permission_classes = [IsActiveSuperAdmin, RecentRecoveryReauthentication]

    @extend_schema(tags=["Backup"], summary="List deployment restore operations", responses={200: RestoreOperationSerializer(many=True), **AUTH_ERRORS})
    def get(self, request):
        return Response(RestoreOperationSerializer(RestoreOperation.objects.all()[:20], many=True).data)

    @extend_schema(tags=["Backup"], summary="Record restore intent for the privileged host supervisor", request=RestoreCreateSerializer, responses={202: RestoreOperationSerializer, 409: OpenApiResponse(description="Deployment restore requires a supervised host."), 400: VALIDATION_ERROR, **REAUTH_ERRORS})
    def post(self, request):
        serializer = RestoreCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        restore = request_restore(request.user, **serializer.validated_data)
        return Response(RestoreOperationSerializer(restore).data, status=status.HTTP_202_ACCEPTED)


class RestoreOperationView(APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=["Backup"], summary="Get restore stage, diff, and decision deadline", responses={200: RestoreOperationSerializer, 404: NOT_FOUND, **AUTH_ERRORS})
    def get(self, request, restore_id):
        return Response(RestoreOperationSerializer(get_object_or_404(RestoreOperation, pk=restore_id)).data)


class RestoreDecisionView(APIView):
    permission_classes = [IsActiveSuperAdmin, RecentRecoveryReauthentication]
    allow_abort_without_reauth = True

    @extend_schema(tags=["Backup"], summary="Decide a quiesced in-place restore", request=RestoreDecisionSerializer,
                   responses={200: RestoreOperationSerializer, 400: OpenApiResponse(
                       description="Invalid decision or a different decision already recorded (restore_decision_recorded)."
                   ), 404: NOT_FOUND, **REAUTH_ERRORS})
    def post(self, request, restore_id):
        serializer = RestoreDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        restore = decide_restore(request.user, restore_id, serializer.validated_data["decision"])
        return Response(RestoreOperationSerializer(restore).data)
