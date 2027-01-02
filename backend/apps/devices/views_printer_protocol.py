from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.devices.errors import DeviceReportErrorSerializer
from apps.devices.serializers_printers import JobSerializer, ResultSerializer, TelemetrySerializer
from apps.devices.services_printer_apply import report_result_acknowledgement
from apps.devices.services_printer_reports import telemetry
from apps.devices.views_printer_common import PRINTER_ERRORS, REPORT_ERRORS, REPORT_VALIDATION, SignedDeviceView


class DevicePrinterTelemetryView(SignedDeviceView):
    @extend_schema(tags=["Device protocol"], summary="Report printer job progress", request=TelemetrySerializer,
                   responses={200: JobSerializer, **PRINTER_ERRORS})
    def post(self, request, pk):
        return Response(JobSerializer(telemetry(request.user, pk, request.data)).data)


class DevicePrinterResultView(SignedDeviceView):
    @extend_schema(tags=["Device protocol"], summary="Report a printer job result", request=ResultSerializer,
                   responses={200: JobSerializer, **REPORT_ERRORS, 400: REPORT_VALIDATION,
                              409: OpenApiResponse(DeviceReportErrorSerializer, description="printer_conflict.")})
    def post(self, request, pk):
        return Response(report_result_acknowledgement(request.user, pk, request.data))
