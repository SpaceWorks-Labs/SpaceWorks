"""Staff setup for the built-in printer's Public Requests queue."""

from django.db import transaction
from django.utils.translation import gettext_lazy
from rest_framework.exceptions import APIException, NotFound, PermissionDenied

from apps.accounts import rbac
from apps.audit.services import record
from apps.machines import access
from apps.machines.models import ServiceQueue
from apps.machines.printer_capabilities import resolve_global_printer_type
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.tenant_migration.gate_runtime import assert_write_allowed

PUBLIC_QUEUE_NAME = "Public Requests"


class PublicPrinterQueueNameConflict(APIException):
    status_code = 409
    default_code = "public_printer_queue_name_conflict"
    default_detail = gettext_lazy('A queue for another machine type is already named "Public Requests".')


def require_printer_queue_authority(makerspace, actor):
    require_module(makerspace, "machine_service")
    printer_type = resolve_global_printer_type()
    if printer_type is None:
        raise NotFound()
    if not access.can_create_machine(actor, makerspace.pk, printer_type):
        raise PermissionDenied()
    return printer_type


def _named_queue(makerspace):
    return rbac.scope_verified_tenant(ServiceQueue.objects.all(), makerspace).filter(name=PUBLIC_QUEUE_NAME)


def public_queue_setting(makerspace, actor):
    printer_type = require_printer_queue_authority(makerspace, actor)
    return _named_queue(makerspace).filter(machine_type=printer_type).first()


@transaction.atomic
def enable_public_queue(makerspace, actor, *, enabled=True):
    assert_write_allowed(makerspace.pk)
    space = require_module_locked(makerspace, "machine_service")
    printer_type = require_printer_queue_authority(space, actor)
    require_space_wide(actor, space.pk, rbac.Action.MANAGE_MACHINES)
    queues = _named_queue(space).select_for_update(no_key=True, of=("self",))
    if enabled:
        queue, created = queues.get_or_create(defaults={"machine_type": printer_type},
                                              makerspace=space, name=PUBLIC_QUEUE_NAME)
    else:
        queue, created = queues.first(), False
        if queue is None:
            return None
    if queue.machine_type_id != printer_type.pk:
        raise PublicPrinterQueueNameConflict()
    if not created and queue.is_active == enabled:
        return queue
    if not created:
        queue.is_active = enabled
        queue.save(update_fields=["is_active", "updated_at"])
    record(actor, "machine_service_queue.public_queue_changed", makerspace=space, target=queue,
           meta={"created": created, "is_active": enabled})
    return queue
