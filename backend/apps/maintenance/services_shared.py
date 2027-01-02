from django.utils.translation import gettext
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as ModelValidationError
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.lock_order import lock_related_makerspaces
from apps.accounts import rbac
from apps.machines import access
from apps.machines.models import Machine
from apps.makerspaces.folded_capabilities import require_capability
from apps.makerspaces.servability import is_servable
from apps.maintenance.exceptions import (
    MaintenanceStatusConflict,
    RetiredMachineMaintenance,
)
from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
from apps.makerspaces.constants import MACHINES_MAINTENANCE


def lock_machine(machine, actor):
    rows = rbac.scope_by_makerspace(actor, Machine.objects.filter(pk=machine.pk))
    row = lock_related_makerspaces(rows, role="write").select_related('makerspace', 'machine_type').select_for_update(
        of=('self', 'machine_type'),
    ).first()
    if row is None:
        raise PermissionDenied()
    return row


def prepare_machine(machine, actor, *, manage, technician=False, work_order=None):
    require_capability(machine.makerspace, MACHINES_MAINTENANCE)
    # Archived makerspaces are soft-deleted for everyone; reject after the row lock
    # reloads the makerspace so a per-machine operator can't complete an in-flight
    # mutation (and finalize an attachment) during the archive->purge window.
    if not is_servable(machine.makerspace):
        raise PermissionDenied()
    if not machine.is_active:
        raise RetiredMachineMaintenance("Machine is retired.")
    allowed = (
        access.can_manage_machine(actor, machine)
        if manage
        else access.can_operate_machine(actor, machine)
    )
    if not allowed and technician:
        # L16: a covering Technician logs and completes maintenance, never edits schedules.
        from apps.maintenance.repairs.authority import technician_may_work_order, technician_on_machine
        allowed = technician_on_machine(actor, machine)
        if not allowed and work_order is not None:
            allowed = (
                work_order.makerspace_id == machine.makerspace_id
                and work_order.machine_id == machine.pk
                and technician_may_work_order(actor, work_order)
            )
    if not allowed:
        raise PermissionDenied()


def clean_text(value, field, *, allow_blank=False):
    if not isinstance(value, str):
        raise ValidationError({field: gettext("Must be a string.")})
    value = value.strip()
    if not value and not allow_blank:
        raise ValidationError({field: gettext("This field may not be blank.")})
    return value


def clean_interval(value):
    if isinstance(value, bool):
        raise ValidationError({"interval_days": gettext("A positive integer is required.")})
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValidationError({"interval_days": gettext("A positive integer is required.")})
    if value <= 0:
        raise ValidationError({"interval_days": gettext("Must be greater than zero.")})
    return value


def clean_date(value, field="next_due"):
    try:
        return MaintenanceSchedule._meta.get_field("next_due").clean(value, None)
    except (ModelValidationError, TypeError, ValueError):
        raise ValidationError({field: gettext("Enter a valid date.")})


def clean_performed_at(value):
    value = timezone.now() if value is None else value
    try:
        value = MaintenanceLog._meta.get_field("performed_at").clean(value, None)
    except (ModelValidationError, TypeError, ValueError):
        raise ValidationError({"performed_at": gettext("Enter a valid date/time.")})
    if timezone.is_naive(value):
        raise ValidationError({"performed_at": gettext("Timezone information is required.")})
    return value


def clean_cost(value):
    if value in (None, ""):
        return None
    try:
        value = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({"cost": gettext("Enter a valid amount.")})
    if not value.is_finite() or value < 0:
        raise ValidationError({"cost": gettext("Must be zero or greater.")})
    try:
        return MaintenanceLog._meta.get_field("cost").clean(value, None)
    except ModelValidationError as exc:
        raise ValidationError({"cost": exc.messages}) from exc


def validate_log_values(*, summary, performed_at, cost, parts_note):
    return {
        "summary": clean_text(summary, "summary"),
        "performed_at": clean_performed_at(performed_at),
        "cost": clean_cost(cost),
        "parts_note": clean_text(parts_note or "", "parts_note", allow_blank=True),
    }


def ensure_idle_transition(machine, set_idle):
    if not set_idle:
        return
    if machine.status != Machine.Status.MAINTENANCE:
        raise MaintenanceStatusConflict(
            "Only a machine in maintenance can be set to idle."
        )


def apply_idle_transition(machine, actor):
    from apps.machines.status_tracking import change_status
    change_status(machine, Machine.Status.IDLE, source="maintenance", actor=actor)
