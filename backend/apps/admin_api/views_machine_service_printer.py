"""Staff printer pack endpoints backed exclusively by generic machine kernel rows."""

from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.machine_access import refuse_if_retired
from apps.admin_api.list_options import PAGE_PARAMETER, page_schema, paginated_response
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.serializers_machine_service_printer import (
    PrinterPoolCorrectionSerializer, PrinterPoolCreateSerializer, PrinterPoolSerializer,
    PrinterPoolVisibilitySerializer, TypedManualUsageResponseSerializer,
    TypedManualUsageSerializer,
)
from apps.admin_api.views_machine_service import _query_int
from apps.admin_api.views_machines_actions import narrow_usage
from apps.audit.command_retry import KEYED, REPEAT_PARAMETER, mark_repeat, sent_key
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.machines import access, role_scope
from apps.machines.models import (
    Machine,
    MachineConsumablePool,
    MachineServiceRequest,
    MachineType,
    MachineUsageEntry,
)
from apps.machines.printer_capabilities import PRINTER_SLUG
from apps.machines.service_consumable_pools import (
    correct_pool,
    create_pool,
    log_typed_manual_usage,
    set_pool_visibility,
)
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_user_queryset, require_user_in_scope
from apps.makerspaces.models import Makerspace


def _space(actor, makerspace_id):
    row = get_object_or_404(rbac.scope_by_makerspace(actor, Makerspace.objects.all(), makerspace_field="id"), pk=makerspace_id)
    require_module(row, "machine_service")
    if not rbac.can(actor, rbac.Action.MANAGE_MACHINES, row.pk):
        raise PermissionDenied()
    return row


TYPE_POOL_FORBIDDEN = OpenApiResponse(description="permission_denied: changing a type-wide pool requires machine-type authority.")


def _require_type_pool_authority(actor, makerspace_id, machine_type):
    if not access.can_create_machine(actor, makerspace_id, machine_type):
        raise PermissionDenied()


def _pool(actor, pk, *, mutable=False):
    gate_local_action(actor, rbac.Action.MANAGE_MACHINES, MachineConsumablePool.objects.all(), pk=pk,
                      before=lambda sid: require_module(sid, "machine_service"))  # 593
    queryset = scoped_pools(
        actor,
        MachineConsumablePool.objects.select_related("makerspace", "machine__machine_type", "machine_type"),
    )
    row = get_object_or_404(queryset, pk=pk)
    require_module(row.makerspace, "machine_service")
    if mutable and row.machine_type_id is not None:
        _require_type_pool_authority(actor, row.makerspace_id, row.machine_type)
    return row


def scoped_pools(actor, queryset):
    """Consumable pools the actor's role scope reaches.

    Machine- and type-scoped pools follow that scope. Pools with neither are
    makerspace-wide shared stock and stay visible to anyone holding MANAGE_MACHINES in
    the space -- they belong to no team, and hiding them would leave shared filament
    unmanageable by everyone rather than by the wrong people.
    """
    queryset = rbac.scope_by_action(
        actor, rbac.Action.MANAGE_MACHINES, queryset, field="makerspace_id"
    )
    manage_scope = rbac.makerspaces_for_action(actor, rbac.Action.MANAGE_MACHINES)
    if manage_scope is rbac.ALL:
        # Detail lookups can span makerspaces even though the list route supplies one.
        # Resolve role scope per represented tenant instead of using action-level ALL as
        # proof that every machine-bound pool is reachable.
        manage_scope = set(queryset.values_list("makerspace_id", flat=True).distinct())
    scoped = role_scope.scoped_related_q(
        actor,
        manage_scope,
        machine_id_paths=("machine_id", "machine_type__machines__id"),
        type_id_paths=("machine__machine_type_id", "machine_type_id"),
    )
    shared = Q(machine__isnull=True, machine_type__isnull=True)
    return queryset.filter(scoped | shared).distinct()


def _scoped_types(actor, makerspace):
    authority = role_scope.manage_scope_for(actor, makerspace.pk)
    scope = role_scope.scope_q_for(
        authority,
        machine_id_paths=("machines__id",),
        type_id_paths=("id",),
    )
    available = Q(makerspace__isnull=True) | Q(makerspace=makerspace)
    return MachineType.objects.filter(available).filter(scope).distinct()


class MachineServicePrinterPoolListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="List machine consumable pools", tags=["Admin machine service"], responses={200: PrinterPoolSerializer(many=True)})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = scoped_pools(
            request.user,
            MachineConsumablePool.objects.filter(makerspace=space).select_related(
                "machine", "machine_type"
            ),
        ).order_by("material", "color", "id")
        return Response(PrinterPoolSerializer(rows, many=True).data)

    @extend_schema(summary="Create a machine consumable pool", tags=["Admin machine service"], request=PrinterPoolCreateSerializer,
                   responses={201: PrinterPoolSerializer, 403: TYPE_POOL_FORBIDDEN,
                              409: OpenApiResponse(description="machine_retired: the pool is bound to a retired machine (1234).")})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        serializer = PrinterPoolCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        machine = None
        if machine_id := data.pop("machine_id", None):
            machine = get_object_or_404(
                Machine.objects.select_related("machine_type").filter(
                    role_scope.scoped_q(request.user, [space.pk]),
                    makerspace=space,
                ),
                pk=machine_id,
            )
            refuse_if_retired(machine)  # 1136(a), 1190: no pool is bound to a retired machine
        machine_type = None
        if machine_type_id := data.pop("machine_type_id", None):
            machine_type = get_object_or_404(
                _scoped_types(request.user, space),
                pk=machine_type_id,
            )
            _require_type_pool_authority(request.user, space.pk, machine_type)
        row = create_pool(
            space,
            request.user,
            machine=machine,
            machine_type=machine_type,
            **data,
        )
        return Response(PrinterPoolSerializer(row).data, status=status.HTTP_201_CREATED)


class MachineServicePrinterPoolDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Read a machine consumable pool", tags=["Admin machine service"], responses={200: PrinterPoolSerializer})
    def get(self, request, pk):
        return Response(PrinterPoolSerializer(_pool(request.user, pk)).data)

    @extend_schema(summary="Change machine consumable pool visibility", tags=["Admin machine service"], request=PrinterPoolVisibilitySerializer,
                   responses={200: PrinterPoolSerializer, 403: TYPE_POOL_FORBIDDEN})
    def patch(self, request, pk):
        pool = _pool(request.user, pk, mutable=True)
        serializer = PrinterPoolVisibilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = set_pool_visibility(pool, request.user, **serializer.validated_data)
        return Response(PrinterPoolSerializer(row).data)


class MachineServicePrinterPoolAdjustmentView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Adjust machine consumable stock", tags=["Admin machine service"], request=PrinterPoolCorrectionSerializer,
                   responses={200: PrinterPoolSerializer, 403: TYPE_POOL_FORBIDDEN, 400: OpenApiResponse(
                       ErrorSerializer, description="Invalid correction or consumable_pool_retired.",
                   ), 409: OpenApiResponse(ErrorSerializer, description="idempotency_conflict: the key was used for a different correction.")},
                   parameters=[REPEAT_PARAMETER, OpenApiParameter(
                       "Idempotency-Key", {"type": "string", "maxLength": 64}, OpenApiParameter.HEADER,
                       description="Optional. A repeat with the same key and correction books nothing and returns the pool.",
                   )])
    def post(self, request, pk):
        pool = _pool(request.user, pk, mutable=True)
        serializer = PrinterPoolCorrectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = correct_pool(pool, request.user, idempotency_key=request.headers.get("Idempotency-Key", ""),
                           **serializer.validated_data)
        return mark_repeat(Response(PrinterPoolSerializer(row).data), row)


class MachineServiceTypedManualUsageView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="List typed manual machine usage",
        operation_id="api_v1_admin_makerspaces_machine_service_typed_manual_usage_list",  # published name (2157)
        tags=["Admin machine service"],
        parameters=[
            OpenApiParameter("machine_type", str, OpenApiParameter.QUERY),
            OpenApiParameter("machine_type_id", int, OpenApiParameter.QUERY),
            PAGE_PARAMETER,
        ],
        responses={200: page_schema("TypedManualUsagePage", TypedManualUsageResponseSerializer)},
    )
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = MachineUsageEntry.objects.filter(
            role_scope.scoped_related_q(
                request.user,
                [space.pk],
                makerspace_field="machine__makerspace_id",
                machine_id_paths=("machine_id",),
                type_id_paths=("machine__machine_type_id",),
            ),
            machine__makerspace=space,
            source=MachineUsageEntry.Source.TYPED_MANUAL,
        ).select_related("member")
        # Prefer the stable id: a slug is not unique across the global/tenant split, so two
        # types sharing one would return each other's usage entries. A malformed value is a
        # 400, never a silent fall-through to the printer default -- returning unrelated data
        # for a bad filter is worse than refusing it.
        if (machine_type_id := _query_int(request, "machine_type_id")) is not None:
            rows = rows.filter(machine__machine_type_id=machine_type_id)
        else:
            machine_type = request.query_params.get("machine_type", PRINTER_SLUG)
            rows = rows.filter(machine__machine_type__slug=machine_type)
        rows = narrow_usage(rows, request.user, space.pk)
        return paginated_response(request, self, rows.order_by("-created_at", "-pk"),
                                  lambda page: TypedManualUsageResponseSerializer(page, many=True).data)

    @extend_schema(summary="Log typed manual machine usage", parameters=KEYED, tags=["Admin machine service"], request=TypedManualUsageSerializer,
                   responses={201: TypedManualUsageResponseSerializer, 400: OpenApiResponse(
                       ErrorSerializer, description="Invalid usage or consumable_pool_retired.",
                   ), 409: OpenApiResponse(description="machine_retired: the machine is retired (1234).")})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        serializer = TypedManualUsageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        machine = get_object_or_404(
            Machine.objects.select_related("machine_type").filter(
                role_scope.scoped_q(request.user, [space.pk]),
                makerspace=space,
            ),
            pk=data.pop("machine_id"),
        )
        refuse_if_retired(machine)  # 1136(a), 1190
        if (member_id := data.get("member")) is not None:
            require_user_in_scope(request.user, space.pk, member_id, "manage_machines")
        pool_id, request_id = data.pop("consumable_pool_id", None), data.pop("service_request_id", None)
        pool = get_object_or_404(
            scoped_pools(request.user, MachineConsumablePool.objects.filter(makerspace=space)),
            pk=pool_id,
        ) if pool_id else None
        service_request = None
        if request_id:
            compatible = (
                Q(assigned_machine_id=machine.pk)
                | Q(assigned_machine__isnull=True, bucket__machine_id=machine.pk)
                | Q(
                    assigned_machine__isnull=True,
                    queue__machine_type_id=machine.machine_type_id,
                )
            )
            service_request = get_object_or_404(
                narrow_user_queryset(role_scope.scoped_service_requests(
                    request.user,
                    MachineServiceRequest.objects.filter(
                        compatible,
                        makerspace=space,
                    ),
                    [space.pk],
                ), request.user, space.pk, "requester_id", "manage_machines"),
                pk=request_id,
            )
        row = log_typed_manual_usage(machine, request.user, pool=pool, service_request=service_request, **data,
                                     idempotency_key=sent_key(request))
        return mark_repeat(Response(TypedManualUsageResponseSerializer(row).data, status=status.HTTP_201_CREATED), row)
