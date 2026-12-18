from drf_spectacular.utils import OpenApiResponse
from rest_framework.exceptions import ParseError
from rest_framework.views import APIView

from apps.devices.authentication import DeviceAuthentication
from apps.devices.errors import DeviceErrorSerializer, DeviceReportErrorSerializer
from apps.devices.permissions import DeviceRoutePermission
from apps.devices.services_adapter_core import check_storable

PRINTER_ERRORS = {
    code: OpenApiResponse(DeviceReportErrorSerializer if code == 409 else DeviceErrorSerializer, description=description)
    for code, description in [(400, "Invalid payload."),
        (401, "Authentication/signature/replay refused."), (403, "Authority or device revoked."),
        (404, "Target outside scope or absent, or the adapter module is turned off."), (409, "Conflicting command/report."),
        (410, "Delivery lease expired."), (423, "Tenant frozen for migration.")]
}

REPORT_ERRORS = {code: OpenApiResponse(DeviceReportErrorSerializer, description=description) for code, description in (
    (401, "not_authenticated or authentication_failed (including a replayed transport nonce)."),
    (403, "permission_denied: device or tenant authority changed."),
    (404, "not_found: the route or current target is unavailable."),
    (406, "not_acceptable."),
    (415, "unsupported_media_type."),
    (423, "tenant_migration_quiesced, space_read_only, or space_suspended."),
    (429, "throttled."),
    (503, "tenant_migration_gate_unavailable, pii_write_fenced, or pii_unavailable."),
)}
REPORT_VALIDATION = OpenApiResponse(
    response={"oneOf": [{"type": "object", "additionalProperties": True},
                        {"type": "array", "items": {"type": "string"}}]},
    description="parse_error, field validation errors, or non-field validation messages.",
)


def check_optional_body(request):
    content_type = getattr(request, "content_type", "application/json").partition(";")[0].strip().lower()
    if content_type == "application/json" and request.body:
        try:
            data = request.data
        except ParseError:
            return
        check_storable({}, data)


class SignedDeviceView(APIView):
    authentication_classes = [DeviceAuthentication]
    permission_classes = [DeviceRoutePermission]
