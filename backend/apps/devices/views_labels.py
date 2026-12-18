from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.devices.adapter_access import require_adapters
from apps.devices.authentication import DeviceAuthentication
from apps.devices.errors import DeviceErrorSerializer, DeviceReportErrorSerializer
from apps.devices.label_access import require_adapter
from apps.devices.models import Device, LabelPrintCommand
from apps.devices.permissions import DeviceRoutePermission
from apps.devices.serializers_labels import (
    LabelCommandSerializer, LabelCreateSerializer, LabelReceiptSerializer, LabelResultSerializer,
)
from apps.devices.services_label_commands import create_label_command
from apps.devices.services_label_delivery import command_content
from apps.devices.services_label_results import report_payload
from apps.devices.views_printer_common import REPORT_ERRORS, REPORT_VALIDATION, check_optional_body
from apps.operations.models import QrPrintBatch

LABEL_ERRORS = {code: OpenApiResponse(DeviceErrorSerializer, description=text)
    for code, text in [(400, "Invalid request."),
        (401, "Authentication required or invalid signature."), (403, "Permission denied."),
        (404, "Command or batch not in scope, or the adapter module is turned off."), (409, "Idempotency or delivery conflict."),
        (410, "Batch no longer available."), (423, "Tenant frozen for migration.")]}
LABEL_ERRORS[400] = OpenApiResponse(
    response={"oneOf": [{"type": "object", "additionalProperties": True},
                        {"type": "array", "items": {"type": "string"}}]},
    description="DRF field/module validation errors or non-field validation messages.",
)


class LabelCommandListView(generics.ListAPIView):
    permission_classes = [IsActiveStaff]
    serializer_class = LabelCommandSerializer

    def batch(self):
        batch = gate_local_action(self.request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all(),
                                  pk=self.kwargs["pk"], before=require_adapter)
        require_adapter(batch.makerspace_id)
        self.check_object_permissions(self.request, batch)
        return batch

    def get_queryset(self):
        batch = self.batch()
        return rbac.scope_by_action(self.request.user, rbac.Action.MANAGE_QR,
            LabelPrintCommand.objects.all()).filter(batch=batch).select_related("command")

    @extend_schema(tags=["Devices"], summary="List label commands for a QR batch",
                   responses={200: LabelCommandSerializer(many=True), **LABEL_ERRORS})
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["Devices"], summary="Send or reprint a QR batch",
                   request=LabelCreateSerializer,
                   responses={200: LabelCommandSerializer, 201: LabelCommandSerializer, **LABEL_ERRORS})
    def post(self, request, pk):
        batch = self.batch()
        serializer = LabelCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        label, created = create_label_command(request.user, batch.pk, **serializer.validated_data)
        return Response(LabelCommandSerializer(label).data, status=201 if created else 200)


class SignedLabelView(APIView):
    authentication_classes = [DeviceAuthentication]
    permission_classes = [DeviceRoutePermission]


class LabelContentView(SignedLabelView):
    def check_permissions(self, request):
        super().check_permissions(request)
        if request.user.kind == Device.Kind.ADAPTER:
            require_adapters(request.user.makerspace_id)

    @extend_schema(tags=["Device protocol"], summary="Download acknowledged label ZIP",
                   responses={(200, "application/zip"): OpenApiResponse(OpenApiTypes.BINARY), **LABEL_ERRORS})
    def get(self, request, pk):
        check_optional_body(request)
        content, filename = command_content(request.user, pk, conceal_previous_key=True)
        response = HttpResponse(content, content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response


class LabelResultView(SignedLabelView):
    @extend_schema(tags=["Device protocol"], summary="Report an idempotent label result",
                   request=LabelResultSerializer,
                   responses={200: LabelReceiptSerializer, **REPORT_ERRORS, 400: REPORT_VALIDATION,
                              409: OpenApiResponse(DeviceReportErrorSerializer, description="label_conflict."),
                              410: OpenApiResponse(DeviceReportErrorSerializer,
                                                   description="label_gone: first result after a batch was removed.")})
    def post(self, request, pk):
        receipt = report_payload(request.user, pk, request.data)
        return Response(LabelReceiptSerializer(receipt).data)
