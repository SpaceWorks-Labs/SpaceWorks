from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.machine_access import resolve_machine
from apps.admin_api.list_options import PAGE_PARAMETER, page_schema, paginated_response
from apps.admin_api.permissions import IsActiveStaff
from apps.machines import access, services
from apps.accounts import rbac
from apps.machines.serializers_actions import MachineStatusResultSerializer
from apps.machines.serializers import (
    LogErrorSerializer,
    LogUsageSerializer,
    MachineErrorLogSerializer,
    MachineSerializer,
    MachineUsageEntrySerializer,
    SetStatusSerializer,
)
from apps.makerspaces.colleague_names import name_rows, namer
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_user_queryset, require_user_in_scope


def _resolved_machine(user, pk):
    machine = resolve_machine(user, pk)
    require_module(machine.makerspace_id, 'machines')
    return machine


def narrow_usage(rows, actor, space_id):
    """Usage rows a unit-limited actor may read: those of their own members, and those that name nobody.

    A row without a member still names someone when it belongs to a job, so it follows the job's requester."""
    named = narrow_user_queryset(rows, actor, space_id, 'member_id', 'manage_machines')
    if named is rows:
        return rows
    nobody = rows.filter(member__isnull=True)
    jobs = narrow_user_queryset(nobody, actor, space_id, 'service_request__requester_id', 'manage_machines')
    return named | nobody.filter(service_request__isnull=True) | jobs


def _logged_by(request, machine, page, serializer):
    """One page of a log; staff of other units are "A colleague" to staff limited to one unit (2304)."""
    return name_rows(page, serializer(page, many=True).data,
                     namer(request.user, machine.makerspace_id, rbac.Action.MANAGE_MACHINES),
                     'logged_by', 'logged_by_username')


class MachineSetStatusView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Set a machine status',
        request=SetStatusSerializer,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            200: MachineStatusResultSerializer,
            400: OpenApiResponse(description='Invalid machine status or machine_job_in_progress.'),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_operate_machine(request.user, machine):
            raise PermissionDenied()
        serializer = SetStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        machine = services.set_status(
            machine,
            request.user,
            serializer.validated_data['status'],
            reason=serializer.validated_data['reason'],
            expected_back_at=serializer.validated_data['expected_back_at'],
        )
        # persona-fx-machines F1: affected bookings only for staff who decide on them.
        if not rbac.can(request.user, rbac.Action.MANAGE_BOOKINGS, machine.makerspace_id):
            machine.affected_bookings = []
        return Response(MachineStatusResultSerializer(machine, context={'request': request}).data)


class MachineRetireView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Retire a machine',
        request=None,
        responses={409: OpenApiResponse(description="machine_has_live_work: upcoming bookings, accepted jobs or running jobs depend on this machine; booking_ids and service_request_ids name them."), 403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."), 200: MachineSerializer},
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        return Response(
            MachineSerializer(services.retire_machine(machine, request.user), context={'request': request}).data
        )


class MachineUnretireView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Reactivate a retired machine',
        request=None,
        responses={403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."), 200: MachineSerializer},
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        return Response(
            MachineSerializer(services.unretire_machine(machine, request.user), context={'request': request}).data
        )


class MachineUsageView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List machine usage entries',
        operation_id='api_v1_admin_machines_usage_list',  # keeps the published name (2157)
        request=None,
        responses={403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."), 200: page_schema('MachineUsageEntryPage', MachineUsageEntrySerializer)}, parameters=[PAGE_PARAMETER],
    )
    def get(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        entries = narrow_usage(machine.usage_entries.select_related('logged_by'), request.user,
                               machine.makerspace_id).order_by('-created_at', '-pk')
        return paginated_response(request, self, entries, lambda page: _logged_by(
            request, machine, page, MachineUsageEntrySerializer))

    @extend_schema(
        tags=['Admin machines'],
        summary='Log machine usage',
        request=LogUsageSerializer,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            201: MachineUsageEntrySerializer,
            400: OpenApiResponse(description='Invalid usage entry.'),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_operate_machine(request.user, machine):
            raise PermissionDenied()
        serializer = LogUsageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if (member_id := data.get('member')) is not None:
            require_user_in_scope(request.user, machine.makerspace_id, member_id, 'manage_machines')
        entry = services.log_usage(
            machine,
            request.user,
            data['hours'],
            data.get('note', ''),
            member=data.get('member'), started_at=data.get('started_at'),
        )
        return Response(
            MachineUsageEntrySerializer(entry).data,
            status=status.HTTP_201_CREATED,
        )


class MachineErrorLogView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List machine error logs',
        operation_id='api_v1_admin_machines_error_logs_list',  # keeps the published name (2157)
        request=None,
        responses={403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."), 200: page_schema('MachineErrorLogPage', MachineErrorLogSerializer)}, parameters=[PAGE_PARAMETER],
    )
    def get(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        rows = machine.error_logs.select_related('logged_by').order_by('-created_at', '-pk')
        return paginated_response(request, self, rows, lambda page: _logged_by(
            request, machine, page, MachineErrorLogSerializer))

    @extend_schema(
        tags=['Admin machines'],
        summary='Log a machine error',
        request=LogErrorSerializer,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            201: MachineErrorLogSerializer,
            400: OpenApiResponse(description='Invalid error log.'),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_operate_machine(request.user, machine):
            raise PermissionDenied()
        serializer = LogErrorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        row = services.log_error(
            machine,
            request.user,
            data['severity'],
            data['message'],
        )
        return Response(
            MachineErrorLogSerializer(row).data,
            status=status.HTTP_201_CREATED,
        )
