from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.admin_api.serializers_machine_types import MachineTypeAccessSerializer
from apps.audit import services as audit
from apps.machines import access, role_scope
from apps.machines.metering import pool_unit_for_metering
from apps.machines.models import Machine, MachineConsumablePool, MachineServiceRequest, MachineType
from apps.machines.serializers import (
    MachineTypeCreateSerializer,
    MachineTypeSerializer,
    MachineTypeUpdateSerializer,
)
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.member_unit_scope import require_space_wide


def _require_type_author(actor, makerspace_id):
    """A machine type names no owner and every unit's machines use it, so its author works for the whole space (2296)."""
    if not rbac.is_space_manager_identity(actor, makerspace_id):
        raise PermissionDenied()
    require_space_wide(actor, makerspace_id, rbac.Action.MANAGE_MACHINES)


class MachineTypeListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List machine types for a makerspace',
        request=None,
        responses={200: MachineTypeAccessSerializer(many=True)},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        if not access.can_see_machines(request.user, makerspace_id):  # no standing: 404 before the module gate
            deny_local(request.user, makerspace_id, before=lambda space_id: require_module(space_id, 'machines'))
        require_module(makerspace_id, 'machines')
        applicable = list(MachineType.objects.filter(
            Q(makerspace__isnull=True) | Q(makerspace_id=makerspace_id)
        ))
        manage_granted = rbac.can(
            request.user, rbac.Action.MANAGE_MACHINES, makerspace_id
        )
        machine_scope = role_scope.manage_scope_for(request.user, makerspace_id)
        direct_actions = {
            action
            for action in {row.managing_action for row in applicable if row.managing_action}
            if rbac.can(request.user, action, makerspace_id)
            and role_scope.grants_directly(request.user, makerspace_id, action)
        }

        if manage_granted and machine_scope is role_scope.EXEMPT:
            reachable_ids = {row.pk for row in applicable}
        else:
            linked_type_ids = machine_scope[0] if manage_granted else frozenset()
            reachable_ids = set(linked_type_ids)
            reachable_ids.update(
                access.scope_machines_for_actor(
                    request.user,
                    Machine.objects.filter(makerspace_id=makerspace_id),
                ).values_list("machine_type_id", flat=True)
            )
            reachable_ids.update(
                row.pk for row in applicable if row.managing_action in direct_actions
            )

        rows = [row for row in applicable if row.pk in reachable_ids]
        for row in rows:
            row.can_create_machine = (
                manage_granted
                and role_scope.scope_covers_type(machine_scope, row)
            ) or row.managing_action in direct_actions
        return Response(MachineTypeAccessSerializer(rows, many=True).data)

    @extend_schema(
        tags=['Admin machines'],
        summary='Create a custom machine type',
        request=MachineTypeCreateSerializer,
        responses={
            201: MachineTypeSerializer,
            400: OpenApiResponse(description='Invalid machine type.'),
        },
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        require_module(makerspace_id, 'machines')
        _require_type_author(request.user, makerspace_id)
        serializer = MachineTypeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            makerspace = require_module_locked(makerspace_id, "machines")
            _require_type_author(request.user, makerspace.pk)
            rows = MachineType.objects.filter(makerspace=makerspace)
            if rows.filter(name__iexact=serializer.validated_data["name"]).exists():
                raise ValidationError({"name": gettext("A machine type with this name already exists in this makerspace.")})
            duplicate_slug = gettext("A machine type with this slug already exists.")
            if rows.filter(slug=serializer.validated_data["slug"]).exists():
                raise ValidationError({"slug": duplicate_slug})
            try:
                with transaction.atomic():
                    machine_type = serializer.save(makerspace=makerspace, is_builtin=False, managing_action="")
            except IntegrityError as exc:
                if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "uniq_lab_machinetype_slug":
                    raise
                raise ValidationError({"slug": duplicate_slug}) from exc
            audit.record(
                request.user, "machine_type.created", makerspace=makerspace, target=machine_type,
            )
        return Response(
            MachineTypeSerializer(machine_type).data,
            status=status.HTTP_201_CREATED,
        )


def _require_metering_unit_change_allowed(machine_type, unit):
    pools = MachineConsumablePool.objects.filter(
        makerspace_id=machine_type.makerspace_id, is_active=True,
    ).filter(Q(machine_type=machine_type) | Q(machine__machine_type=machine_type))
    locked_units = list(pools.select_for_update(of=("self",)).order_by("pk").values_list("unit", flat=True))
    if any(pool_unit != pool_unit_for_metering(unit) for pool_unit in locked_units):
        raise ValidationError({
            "capability_config": gettext("Retire active pools in another unit before changing the metering unit."),
            "code": "machine_type_pool_unit_conflict",
        })
    jobs = MachineServiceRequest.objects.filter(makerspace_id=machine_type.makerspace_id).filter(
        Q(assigned_machine__machine_type=machine_type)
        | Q(bucket__machine__machine_type=machine_type)
        | Q(queue__machine_type=machine_type)
    )
    if jobs.filter(
        Q(status=MachineServiceRequest.Status.IN_PROGRESS) | Q(reserved_grams__gt=0) | Q(reserved_quantity__gt=0),
    ).exists():
        raise ValidationError({
            "capability_config": gettext("Finish jobs in progress or with reserved stock before changing the metering unit."),
            "code": "machine_type_jobs_in_flight",
        })


class MachineTypeDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Update a custom machine type',
        request=MachineTypeUpdateSerializer,
        responses={
            200: MachineTypeSerializer,
            400: OpenApiResponse(description="Invalid or built-in machine type, machine_type_pool_unit_conflict, or machine_type_jobs_in_flight."),
            403: OpenApiResponse(description='Machine management permission required.'),
            404: OpenApiResponse(description='Machine type not found.'),
        },
    )
    def patch(self, request, makerspace_id, pk, *args, **kwargs):
        require_module(makerspace_id, 'machines')
        _require_type_author(request.user, makerspace_id)
        try:
            with transaction.atomic():
                lock_makerspaces((makerspace_id,), role="write", serialize=True)
                _require_type_author(request.user, makerspace_id)
                machine_type = get_object_or_404(
                    MachineType.objects.select_for_update(no_key=True).filter(
                        Q(makerspace_id=makerspace_id) | Q(makerspace__isnull=True)
                    ),
                    pk=pk,
                )
                if machine_type.is_builtin or machine_type.makerspace_id is None:
                    raise ValidationError(gettext('Built-in machine types cannot be changed.'))
                serializer = MachineTypeUpdateSerializer(machine_type, data=request.data, partial=True)
                serializer.is_valid(raise_exception=True)
                if "capability_config" in serializer.validated_data:
                    unit = serializer.validated_data["capability_config"]["metering_unit"]
                    if unit != (machine_type.capability_config or {}).get("metering_unit"):
                        _require_metering_unit_change_allowed(machine_type, unit)
                machine_type = serializer.save()
                audit.record(
                    request.user,
                    'machine_type.updated',
                    makerspace=machine_type.makerspace,
                    target=machine_type,
                    target_type='machine_type',
                )
        except IntegrityError:
            raise ValidationError(
                gettext('A machine type with this slug already exists.')
            )
        return Response(MachineTypeSerializer(machine_type).data)
