from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.inventory.search import apply_q
from apps.accounts import rbac
from apps.admin_api.machine_access import resolve_machine
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.machines import access
from apps.machines.models import Machine, MachineType
from apps.machines.serializers import MachineListResponseSerializer, MachineSerializer
from apps.machines.usage_totals import annotate_machine_usage
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module, require_module_locked


class _MachinePagination(PageNumberPagination):
    # A page size comfortably above any realistic per-lab machine count, with an
    # opt-in ?page_size override and next/previous links so large fleets still page.
    page_size = 200
    page_size_query_param = 'page_size'
    max_page_size = 500


def _resolved_machine(user, pk):
    machine = resolve_machine(user, pk)
    require_module(machine.makerspace_id, 'machines')
    return machine


def _service_summaries(actor, machines, capabilities=None):
    """Batched queue summaries, only where the actor may MANAGE that machine's service work.

    Roster visibility alone never reveals workload: the per-machine edit capability is
    machine-scope aware, and the tenant must have `machine_service` on.
    """
    from apps.machines.service_queue_eta import machine_queue_summaries_for
    from apps.makerspaces.platform import module_enabled
    machines = list(machines)
    capabilities = capabilities if capabilities is not None else access.capabilities_for_machines(actor, machines)
    # One module check per makerspace, not per row: module_enabled reads tenant
    # servability (restore state) and would make the list an N+1.
    service_on = {}
    allowed = []
    for machine in machines:
        if not capabilities.get(machine.pk, {}).get('can_edit'):
            continue
        if machine.makerspace_id not in service_on:
            service_on[machine.makerspace_id] = module_enabled(machine.makerspace, 'machine_service')
        if service_on[machine.makerspace_id]:
            allowed.append(machine)
    return machine_queue_summaries_for(allowed) if allowed else {}


def _context(request, machines):
    capabilities = access.capabilities_for_machines(request.user, machines)
    return {'request': request, 'machine_capabilities': capabilities,
            'service_queue_summaries': _service_summaries(request.user, machines, capabilities)}


def _machine_types_for(makerspace_id):
    return (rbac.scope_verified_tenant(MachineType.objects.all(), makerspace_id) |
            MachineType.objects.filter(makerspace__isnull=True))


def _require_space_standing(actor, makerspace_id):
    """No standing and an unused id answer the same 404, before the module gate can say anything (593, 733)."""
    if not access.can_see_machines(actor, makerspace_id):
        deny_local(actor, makerspace_id, before=lambda space_id: require_module(space_id, 'machines'))


class MachineListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List machines in a makerspace',
        request=None,
        parameters=[
            OpenApiParameter(
                name='q', type=str, location=OpenApiParameter.QUERY, required=False,
                description='Full-text search over name, location, firmware version and notes.',
            ),
        ],
        responses={200: MachineListResponseSerializer},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        _require_space_standing(request.user, makerspace_id)
        require_module(makerspace_id, 'machines')
        queryset = access.scope_machines_for_actor(
            request.user,
            Machine.objects.select_related('makerspace', 'machine_type', 'warranty')
            .filter(makerspace_id=makerspace_id)
            # `Machine` declares no `Meta.ordering`, so this paginated list had no ORDER BY
            # at all: Postgres may return rows in any order per page, which lets a row
            # repeat on one page and vanish from another. `pk` is the tiebreaker -- ordering
            # by name alone is still unstable wherever two machines share one.
            .order_by('machine_type__name', 'name', 'pk'),
        )
        queryset = annotate_machine_usage(queryset)
        query = request.query_params.get('q', '')
        if query.strip():
            queryset = apply_q(queryset, query)
        paginator = _MachinePagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        capabilities = access.capabilities_for_machines(request.user, page)
        return Response(
            {
                'count': paginator.page.paginator.count,
                'next': paginator.get_next_link(),
                'previous': paginator.get_previous_link(),
                'results': MachineSerializer(
                    page,
                    many=True,
                    context={
                        'request': request,
                        'machine_capabilities': capabilities,
                        'service_queue_summaries': _service_summaries(request.user, page, capabilities),
                    },
                ).data,
            }
        )

    @extend_schema(
        tags=['Admin machines'],
        summary='Create a machine',
        request=MachineSerializer,
        responses={
            201: MachineSerializer,
            400: OpenApiResponse(description='Invalid machine details.'),
            404: OpenApiResponse(description='Unknown machine type, or one outside this makerspace.'),
        },
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        _require_space_standing(request.user, makerspace_id)
        makerspace = require_module(makerspace_id, 'machines')
        serializer = MachineSerializer(data=request.data, context={'machine_types': _machine_types_for(makerspace_id)})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        machine_type = get_object_or_404(
            _machine_types_for(makerspace_id),
            pk=data['machine_type'].pk,
        )
        if not access.can_create_machine(request.user, makerspace_id, machine_type):
            raise PermissionDenied()
        with transaction.atomic():
            require_module_locked(makerspace, 'machines')
            limits.check_quota(makerspace, 'machines', adding=1)
            machine = Machine.objects.create(
                makerspace=makerspace,
                machine_type=machine_type,
                created_by=request.user,
                name=data['name'],
                location=data.get('location', ''),
                notes=data.get('notes', ''),
                firmware_version=data.get('firmware_version', ''),
                camera_feed_url=data.get('camera_feed_url', ''),
                public_fields=data.get('public_fields', []),
                type_payload=data.get('type_payload', {}),
            )
            audit.record(
                request.user,
                'machine.created',
                makerspace=machine.makerspace,
                target=machine,
                target_type='machine',
            )
        return Response(
            MachineSerializer(machine, context=_context(request, [machine])).data,
            status=status.HTTP_201_CREATED,
        )


class MachineDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Retrieve a machine',
        request=None,
        responses={403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."), 200: MachineSerializer},
    )
    def get(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        return Response(MachineSerializer(machine, context=_context(request, [machine])).data)

    @extend_schema(
        tags=['Admin machines'],
        summary='Update a machine',
        request=MachineSerializer,
        responses={
            403: OpenApiResponse(description="Staff in this makerspace without manage_machines (593(1), 744). An unknown machine, one outside your scope, a foreign makerspace or a non-staff caller answers 404."),
            200: MachineSerializer,
            400: OpenApiResponse(description='Invalid machine details; machine_type_id is refused with code machine_type_immutable because the type cannot change after creation (decision 1131).'),
            409: OpenApiResponse(description='machine_retired: a retired machine takes no edits until it is reactivated (decision 1131).'),
        },
    )
    def patch(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_manage_machine(request.user, machine):
            raise PermissionDenied()
        if not machine.is_active:
            from apps.machines.service_errors import MachineRetired
            raise MachineRetired()
        if hasattr(request.data, 'keys') and 'machine_type_id' in request.data:
            from rest_framework.exceptions import ErrorDetail
            raise ValidationError({'machine_type_id': [ErrorDetail(
                gettext('The machine type cannot be changed after creation.'), code='machine_type_immutable')]})
        serializer = MachineSerializer(machine, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            lock_makerspaces((machine.makerspace_id,), role='write')
            machine = serializer.save()
            audit.record(
                request.user,
                'machine.updated',
                makerspace=machine.makerspace,
                target=machine,
                target_type='machine',
            )
        return Response(
            MachineSerializer(machine, context=_context(request, [machine])).data
        )
