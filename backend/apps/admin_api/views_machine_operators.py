from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.machine_access import refuse_if_retired, resolve_machine
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.request_parsing import require_object
from apps.machines import access, services
from apps.machines.serializers import (
    AssignOperatorSerializer,
    MachineOperatorSerializer,
)
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_user_queryset, require_user_in_scope
from apps.openapi_errors import errors

def _resolved_machine(user, pk):
    machine = resolve_machine(user, pk)
    require_module(machine.makerspace_id, 'machines')
    return machine


def _delegation_machine(actor, pk):
    machine = _resolved_machine(actor, pk)
    if not access.can_delegate_operators(actor, machine):
        raise PermissionDenied()
    return machine


def _operator_target(actor, machine, user_id, target_level):
    if not access.can_assign_operator(actor, machine, target_level):
        raise PermissionDenied()
    require_user_in_scope(actor, machine.makerspace_id, user_id, "manage_machines")
    target = User.objects.filter(pk=user_id, makerspace_memberships__makerspace_id=machine.makerspace_id).first()
    if not access.can_hold_operator(target, machine.makerspace_id):
        raise Http404()
    return target


class MachineOperatorsView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List machine operators',
        request=None,
        responses={200: MachineOperatorSerializer(many=True), **errors(401, 403, 404)},
    )
    def get(self, request, pk, *args, **kwargs):
        machine = _resolved_machine(request.user, pk)
        if not access.can_manage_machine(request.user, machine):
            raise PermissionDenied()
        rows = narrow_user_queryset(machine.operators.select_related('user', 'assigned_by'), request.user,
                                    machine.makerspace_id, 'user_id', 'manage_machines')
        return Response(MachineOperatorSerializer(rows, many=True, context={"request": request}).data)

    @extend_schema(
        tags=['Admin machines'],
        summary='Assign a machine operator',
        description='Requires current machine assignment authority and recent reauthentication. Gains queue an optional private notice; reducing manage/full authority queues a mandatory security confirmation.',
        request=AssignOperatorSerializer,
        responses={
            201: MachineOperatorSerializer,
            **errors(400, 401, 403, 404, 423, 503),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        machine = _delegation_machine(request.user, pk)
        serializer = AssignOperatorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        target = _operator_target(request.user, machine, data['user_id'], data['access_level'])
        row = services.assign_operator(
            machine,
            request.user,
            target,
            data['access_level'],
        )
        return Response(
            MachineOperatorSerializer(row, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class MachineOperatorDetailView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='Update a machine operator',
        description='Requires current machine assignment authority and recent reauthentication. No-op assignments do not notify. Reducing manage/full authority queues a mandatory security confirmation.',
        request=AssignOperatorSerializer,
        responses={
            200: MachineOperatorSerializer,
            **errors(400, 401, 403, 404, 423, 503),
        },
    )
    def patch(self, request, pk, user_pk, *args, **kwargs):
        machine = _delegation_machine(request.user, pk)
        payload = require_object(request.data, "non_field_errors").copy()
        payload['user_id'] = user_pk
        serializer = AssignOperatorSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        level = serializer.validated_data['access_level']
        target = _operator_target(request.user, machine, user_pk, level)
        row = services.assign_operator(machine, request.user, target, level)
        return Response(MachineOperatorSerializer(row, context={"request": request}).data)

    @extend_schema(
        tags=['Admin machines'],
        summary='Remove a machine operator',
        description='Requires current machine assignment authority and recent reauthentication. Removing manage/full authority queues a mandatory security receipt. Replayed removal is silent.',
        request=None,
        responses={204: None, **errors(401, 403, 404, 423, 503)},
    )
    def delete(self, request, pk, user_pk, *args, **kwargs):
        machine = _delegation_machine(request.user, pk)
        refuse_if_retired(machine)
        require_user_in_scope(request.user, machine.makerspace_id, user_pk, "manage_machines")
        operator = machine.operators.select_related("user").filter(user_id=user_pk).first()
        if operator is not None:
            services.remove_operator(machine, request.user, operator.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
