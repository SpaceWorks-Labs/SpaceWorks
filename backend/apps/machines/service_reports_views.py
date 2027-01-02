from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.machines import role_scope
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff, IsActiveSuperAdmin
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.machines.service_reports import build_machine_service_report, build_printer_service_report, report_sections
from apps.machines.service_reports_serializers import MachineServiceReportSerializer, PrinterServiceReportSerializer
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace
from apps.operations.views_report_helpers import _date_range


DATE_RANGE_PARAMETERS = [
    OpenApiParameter("start", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("end", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("machine_type", str, OpenApiParameter.QUERY),
]
REPORT_RESPONSE = PolymorphicProxySerializer(
    component_name="MachineServiceReportResponse",
    serializers=[MachineServiceReportSerializer, PrinterServiceReportSerializer],
    resource_type_field_name=None,
)

ERROR_RESPONSES = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid request."),
    401: OpenApiResponse(description="Authentication credentials were not provided."),
    403: OpenApiResponse(description="Machine management permission required."),
    404: OpenApiResponse(description="Not found."),
}


class MakerspaceMachineServiceReportView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machine service"], summary="Retrieve makerspace machine-service report", request=None, parameters=DATE_RANGE_PARAMETERS, responses={200: REPORT_RESPONSE, **ERROR_RESPONSES})
    def get(self, request, makerspace_id, *args, **kwargs):
        require_module(makerspace_id, "reports")
        require_module(makerspace_id, "machine_service")
        if not rbac.can(request.user, rbac.Action.MANAGE_MACHINES, makerspace_id):
            raise PermissionDenied()
        # The report carries per-machine hours, consumption and payment snapshots, so it
        # is narrowed to the machines this role actually runs. An exempt actor (space
        # manager, superadmin) resolves to an empty filter and sees the whole lab.
        machine_scope = role_scope.manage_scope_for(request.user, makerspace_id)
        # Decision 627 rule 2: the report days are the SPACE's calendar days, never the platform zone.
        date_range = _date_range(request, Makerspace.objects.get(pk=makerspace_id))
        if request.query_params.get("machine_type") == "3d_printer":
            # Money of every unit, like the "printer-service" report (decisions 2204 and 2219).
            require_space_wide(request.user, makerspace_id, rbac.Action.MANAGE_MACHINES)
            result = build_printer_service_report(
                makerspace_id, date_range=date_range, machine_scope=machine_scope
            )
            return Response(PrinterServiceReportSerializer({"printer_metrics": result.records}).data)
        return Response(MachineServiceReportSerializer(report_sections(build_machine_service_report(makerspace_id, date_range=date_range, machine_scope=machine_scope))).data)


class SuperadminMachineServiceReportView(APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=["Admin machine service"], summary="Retrieve aggregate machine-service report", request=None, parameters=DATE_RANGE_PARAMETERS, responses={200: REPORT_RESPONSE, **ERROR_RESPONSES})
    def get(self, request, *args, **kwargs):
        if not _is_superadmin(request.user):
            raise PermissionDenied()
        if request.query_params.get("machine_type") == "3d_printer":
            # This aggregate cannot use a per-makerspace module gate; the builder scopes
            # its rows to makerspaces with printing enabled instead.
            result = build_printer_service_report(None, date_range=_date_range(request))
            return Response(PrinterServiceReportSerializer({"printer_metrics": result.records}).data)
        return Response(MachineServiceReportSerializer(report_sections(build_machine_service_report(None, date_range=_date_range(request)))).data)


def _is_superadmin(user):
    return bool(getattr(user, "is_superuser", False) or getattr(user, "role", None) == User.Role.SUPERADMIN)


