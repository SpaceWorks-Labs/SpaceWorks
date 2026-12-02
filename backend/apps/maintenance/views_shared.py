from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from apps.accounts import rbac
from apps.admin_api.machine_access import refuse_without_machine_authority
from apps.machines import access
from apps.machines.models import Machine
from apps.makerspaces.folded_capabilities import MACHINES_MAINTENANCE, require_capability
from apps.makerspaces.models import Makerspace
from apps.maintenance.models import (
    MaintenanceLog,
    MaintenanceLogDocument,
    MaintenanceSchedule,
)


class MaintenancePagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = "page_size"
    max_page_size = 500


def _maintenance_first(space_id):
    # 448/622: the maintenance capability's off-state 404 answers ahead of the 744 403.
    require_capability(get_object_or_404(Makerspace, pk=space_id), MACHINES_MAINTENANCE)


def _hidden_machine_refusal(actor, machine):
    """Scoped miss on an existing machine: staff without manage_machines get 403 (593(1), 744)."""
    if machine is not None:
        refuse_without_machine_authority(actor, machine, before=_maintenance_first)


def resolve_collection(actor, makerspace_id, machine_id, *, manage=False):
    makerspace = get_object_or_404(
        rbac.scope_by_makerspace(
            actor, Makerspace.objects.all(), makerspace_field="id",
        ),
        pk=makerspace_id,
    )
    base = Machine.objects.select_related("makerspace", "machine_type")
    scoped = access.scope_machines_for_actor(actor, base)
    if not scoped.filter(pk=machine_id, makerspace=makerspace).exists():
        _hidden_machine_refusal(actor, base.filter(pk=machine_id, makerspace=makerspace).first())
    machine = get_object_or_404(scoped, pk=machine_id, makerspace=makerspace)
    require_capability(makerspace, MACHINES_MAINTENANCE)
    require_machine_access(actor, machine, manage=manage)
    return machine


def resolve_schedule(actor, pk, *, manage=True):
    machines = access.scope_machines_for_actor(
        actor, Machine.objects.select_related("makerspace", "machine_type"),
    )
    rows = rbac.scope_by_makerspace(actor, MaintenanceSchedule.objects.select_related(
        "machine", "machine__makerspace", "machine__machine_type",
    ), makerspace_field="machine__makerspace_id")
    if not rows.filter(machine__in=machines, pk=pk).exists():
        hidden = rows.filter(pk=pk).first()
        _hidden_machine_refusal(actor, hidden.machine if hidden else None)
    schedule = get_object_or_404(rows.filter(machine__in=machines), pk=pk)
    require_capability(schedule.machine.makerspace, MACHINES_MAINTENANCE)
    require_machine_access(actor, schedule.machine, manage=manage)
    return schedule


def resolve_log(actor, pk):
    machines = access.scope_machines_for_actor(actor, Machine.objects.all())
    rows = rbac.scope_by_makerspace(actor, MaintenanceLog.objects.select_related(
        "machine", "machine__makerspace", "machine__machine_type",
    ), makerspace_field="machine__makerspace_id")
    if not rows.filter(machine__in=machines, pk=pk).exists():
        hidden = rows.filter(pk=pk).first()
        _hidden_machine_refusal(actor, hidden.machine if hidden else None)
    log = get_object_or_404(rows.filter(machine__in=machines), pk=pk)
    require_capability(log.machine.makerspace, MACHINES_MAINTENANCE)
    require_machine_access(actor, log.machine, manage=False)
    return log


def resolve_document(actor, pk, *, manage=False):
    machines = access.scope_machines_for_actor(actor, Machine.objects.all())
    rows = rbac.scope_by_makerspace(actor, MaintenanceLogDocument.objects.select_related(
        "log", "log__machine", "log__machine__makerspace",
        "log__machine__machine_type",
    ), makerspace_field="log__machine__makerspace_id")
    if not rows.filter(log__machine__in=machines, pk=pk).exists():
        hidden = rows.filter(pk=pk).first()
        _hidden_machine_refusal(actor, hidden.log.machine if hidden else None)
    document = get_object_or_404(rows.filter(log__machine__in=machines), pk=pk)
    require_capability(document.log.machine.makerspace, MACHINES_MAINTENANCE)
    require_machine_access(actor, document.log.machine, manage=manage)
    return document


def require_machine_access(actor, machine, *, manage):
    allowed = (
        access.can_manage_machine(actor, machine)
        if manage
        else access.can_operate_machine(actor, machine)
    )
    if not allowed:
        raise PermissionDenied()


def page_response(paginator, page, serializer, *, context=None):
    return Response({
        "count": paginator.page.paginator.count,
        "next": paginator.get_next_link(),
        "previous": paginator.get_previous_link(),
        "results": serializer(page, many=True, context=context or {}).data,
    })
