"""Read-only authorization for machine types, operators and consumables."""

from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.makerspaces.guards import require_module

from .http_tenant_authority_types import WriteAuthority


def _type_write(view, makerspace_id):
    from apps.machines.models import MachineType

    require_module(makerspace_id, "machines")
    if not rbac.is_space_manager_identity(view.request.user, makerspace_id):
        raise PermissionDenied()
    if "pk" in view.kwargs:
        get_object_or_404(MachineType, pk=view.kwargs["pk"], makerspace_id=makerspace_id, is_builtin=False)


def _operator_target(view):
    from apps.machines.serializers import AssignOperatorSerializer

    request = view.request
    if request.method == "DELETE":
        return get_object_or_404(get_user_model(), pk=view.kwargs["user_pk"]), None
    data = request.data.copy()
    if request.method == "PATCH":
        data["user_id"] = view.kwargs["user_pk"]
    payload = AssignOperatorSerializer(data=data)
    payload.is_valid(raise_exception=True)
    target = get_object_or_404(get_user_model(), pk=payload.validated_data["user_id"])
    return target, payload.validated_data["access_level"]


def _operator_write(view, _makerspace_id):
    from apps.admin_api.views_machine_operators import _resolved_machine
    from apps.machines import access
    from apps.machines.models import MachineOperator

    request = view.request
    actor = request.user
    machine = _resolved_machine(actor, view.kwargs["pk"])
    if not access.can_delegate_operators(actor, machine):
        raise PermissionDenied()
    target, level = _operator_target(view)
    if level is not None and level not in MachineOperator.AccessLevel.values:
        raise PermissionDenied()
    existing = MachineOperator.objects.filter(machine=machine, user=target).values_list("access_level", flat=True).first()
    if request.method == "DELETE" and existing is None:
        raise NotFound()
    if level is not None and not access.is_active_member(target, machine.makerspace_id):
        raise PermissionDenied()
    if not access.can_assign_operator(actor, machine, target_level=level or existing, existing_level=existing):
        raise PermissionDenied()


def _consumable_manage(view, _makerspace_id):
    from apps.admin_api.views_machine_consumables import _machine_for
    from apps.machines import access
    from apps.machines.serializers_consumables import LinkMachineConsumableSerializer

    request = view.request
    machine = _machine_for(request.user, view.kwargs["pk"], access.can_manage_machine)
    if request.method == "DELETE":
        get_object_or_404(machine.consumables.all(), pk=view.kwargs["cid"])
    else:
        payload = LinkMachineConsumableSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        product = payload.validated_data.get("product")
        if product is not None and product.makerspace_id != machine.makerspace_id:
            raise NotFound()


def _consumable_operate(view, _makerspace_id):
    from apps.admin_api.views_machine_consumables import _machine_for
    from apps.machines import access

    machine = _machine_for(view.request.user, view.kwargs["pk"], access.can_operate_machine)
    get_object_or_404(machine.consumables.all(), pk=view.kwargs["cid"])


_TYPE_WRITE = WriteAuthority("rbac.is_space_manager_identity", _type_write)
_OPERATOR_WRITE = WriteAuthority("machines.access.can_assign_operator", _operator_write)
_CONSUMABLE_MANAGE = WriteAuthority("machines.access.can_manage_machine", _consumable_manage)

WRITE_AUTHORITIES = {
    ("admin-machine-types", "POST"): _TYPE_WRITE,
    ("admin-machine-type-detail", "PATCH"): _TYPE_WRITE,
    ("admin-machine-operators", "POST"): _OPERATOR_WRITE,
    ("admin-machine-operator-detail", "PATCH"): _OPERATOR_WRITE,
    ("admin-machine-operator-detail", "DELETE"): _OPERATOR_WRITE,
    ("admin-machine-consumables", "POST"): _CONSUMABLE_MANAGE,
    ("admin-machine-consumable-detail", "DELETE"): _CONSUMABLE_MANAGE,
    ("admin-machine-consumption-log", "POST"): WriteAuthority("machines.access.can_operate_machine", _consumable_operate),
}
