from datetime import date

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit.command_retry import booked_before, intent
from apps.audit.services import record
from apps.accounts import rbac
from apps.maintenance.exceptions import InactiveMaintenanceSchedule
from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
from apps.maintenance.recurrence import clean_anchor, next_due_after_completion
from apps.maintenance.notifications import notify_maintenance_lifecycle
from apps.maintenance.services_shared import (
    apply_idle_transition,
    clean_date,
    clean_interval,
    clean_text,
    ensure_idle_transition,
    lock_machine,
    prepare_machine,
    validate_log_values,
)


def _logged_before(machine, actor, key, **sent):
    """The caller holds the machine's lock, so a second send of one press finds the log of the first (money-once)."""
    return booked_before(MaintenanceLog.objects, machine, actor=actor, key=key, area="maintenance-log",
                         actions=("maintenance.logged",), lookup={"meta__machine_id": machine.pk}, payload=intent(sent))


def _append_log(machine, actor, values, ledger=None, retry=None):
    ledger = ledger or {}
    log = MaintenanceLog.objects.create(
        machine=machine,
        performed_by=actor,
        cost_currency=ledger.get("currency") or "",
        **values,
    )
    from .ledger import post_machine_log
    post_machine_log(actor, log, method=ledger.get("method"), currency=log.cost_currency)
    metadata = {"machine_id": machine.pk}
    if values["cost"] is not None:
        metadata["cost"] = str(values["cost"])
        metadata["cost_currency"] = log.cost_currency
    if retry:
        metadata["retry_key"] = retry["retry_key"]
        metadata["retry_digest"] = retry["retry_digest"]
    record(
        actor,
        "maintenance.logged",
        makerspace=machine.makerspace,
        target=log,
        meta=metadata,
    )
    return log


@transaction.atomic
def log_maintenance(
    machine, *, actor, summary, performed_at=None, cost=None,
    parts_note="", set_idle=False, cost_method=None, cost_currency=None, work_order=None,
    idempotency_key="",
):
    machine = lock_machine(machine, actor)
    prepare_machine(machine, actor, manage=False, technician=True, work_order=work_order)
    prior, retry = _logged_before(
        machine, actor, idempotency_key, summary=summary, performed_at=performed_at, cost=cost, parts_note=parts_note,
        set_idle=set_idle, cost_method=cost_method, cost_currency=cost_currency)
    if prior is not None:
        return prior
    ensure_idle_transition(machine, set_idle)
    values = validate_log_values(
        summary=summary, performed_at=performed_at, cost=cost,
        parts_note=parts_note,
    )
    log = _append_log(machine, actor, values, {"method": cost_method, "currency": cost_currency}, retry)
    if set_idle:
        apply_idle_transition(machine, actor)
    notify_maintenance_lifecycle(log, "logged")
    return log


@transaction.atomic
def create_schedule(machine, *, actor, description, interval_days, next_due, anchor="completion", trigger="days", usage_hours=None, job_count=None, blocks_use=False):
    machine = lock_machine(machine, actor)
    prepare_machine(machine, actor, manage=True)
    schedule = MaintenanceSchedule(
        machine=machine,
        description=clean_text(description, "description"),
        anchor=clean_anchor(anchor),
        trigger=trigger, usage_hours=usage_hours, job_count=job_count, blocks_use=bool(blocks_use),
        interval_days=clean_interval(interval_days),
        next_due=_schedule_date(next_due),
        created_by=actor,
    )
    from .meters import validate_meter
    validate_meter(schedule)
    from django.core.exceptions import ValidationError as ModelValidationError
    try:
        schedule.full_clean()
    except ModelValidationError as exc:
        raise ValidationError(exc.message_dict) from exc
    schedule.save()
    record(
        actor, "maintenance.schedule_created",
        makerspace=machine.makerspace, target=schedule,
        meta={"machine_id": machine.pk, "interval_days": schedule.interval_days},
    )
    notify_maintenance_lifecycle(schedule, "schedule_created")
    return schedule


@transaction.atomic
def update_schedule(schedule, *, actor, **changes):
    machine = lock_machine(schedule.machine, actor)
    prepare_machine(machine, actor, manage=True)
    schedule = rbac.scope_by_makerspace(
        actor, MaintenanceSchedule.objects.select_for_update(), makerspace_field="machine__makerspace_id",
    ).get(
        pk=schedule.pk, machine=machine,
    )
    allowed = {"description", "interval_days", "next_due", "anchor", "trigger", "usage_hours", "job_count",
               "blocks_use"}
    unknown = sorted(set(changes) - allowed)
    if unknown:
        raise ValidationError({name: gettext("This field cannot be changed.") for name in unknown})
    if not schedule.is_active:
        raise InactiveMaintenanceSchedule("Maintenance schedule is inactive.")
    if "anchor" in changes:
        schedule.anchor = clean_anchor(changes["anchor"])
    if "description" in changes:
        schedule.description = clean_text(changes["description"], "description")
    if "interval_days" in changes:
        schedule.interval_days = clean_interval(changes["interval_days"])
    if "next_due" in changes:
        schedule.next_due = _schedule_date(changes["next_due"])
    from .meters import validate_meter
    for field in ("trigger", "usage_hours", "job_count", "blocks_use"):
        if field in changes:
            setattr(schedule, field, changes[field])
    validate_meter(schedule)
    from django.core.exceptions import ValidationError as ModelValidationError
    try:
        schedule.full_clean()
    except ModelValidationError as exc:
        raise ValidationError(exc.message_dict) from exc
    if changes:
        schedule.save(update_fields=[*changes.keys(), "updated_at"])
        record(
            actor, "maintenance.schedule_updated",
            makerspace=machine.makerspace, target=schedule,
            meta={"changed_fields": sorted(changes)},
        )
        notify_maintenance_lifecycle(schedule, "schedule_updated")
    return schedule


@transaction.atomic
def deactivate_schedule(schedule, *, actor):
    machine = lock_machine(schedule.machine, actor)
    prepare_machine(machine, actor, manage=True)
    schedule = rbac.scope_by_makerspace(
        actor, MaintenanceSchedule.objects.select_for_update(), makerspace_field="machine__makerspace_id",
    ).get(
        pk=schedule.pk, machine=machine,
    )
    if not schedule.is_active:
        return schedule
    schedule.is_active = False
    schedule.save(update_fields=["is_active", "updated_at"])
    record(
        actor, "maintenance.schedule_deactivated",
        makerspace=machine.makerspace, target=schedule,
        meta={"machine_id": machine.pk},
    )
    notify_maintenance_lifecycle(schedule, "schedule_deactivated")
    return schedule


@transaction.atomic
def complete_due(
    schedule, *, actor, summary, performed_at=None, cost=None,
    parts_note="", set_idle=False, cost_method=None, cost_currency=None, idempotency_key="",
):
    machine = lock_machine(schedule.machine, actor)
    prepare_machine(machine, actor, manage=True, technician=True)
    prior, retry = _logged_before(
        machine, actor, idempotency_key, schedule=schedule, summary=summary, performed_at=performed_at, cost=cost,
        parts_note=parts_note, set_idle=set_idle, cost_method=cost_method, cost_currency=cost_currency)
    if prior is not None:
        return prior
    schedule = rbac.scope_by_makerspace(
        actor, MaintenanceSchedule.objects.select_for_update(), makerspace_field="machine__makerspace_id",
    ).get(
        pk=schedule.pk, machine=machine,
    )
    if not schedule.is_active:
        raise InactiveMaintenanceSchedule("Maintenance schedule is inactive.")
    ensure_idle_transition(machine, set_idle)
    values = validate_log_values(
        summary=summary, performed_at=performed_at, cost=cost,
        parts_note=parts_note,
    )
    old_due = schedule.next_due
    log = _append_log(machine, actor, values, {"method": cost_method, "currency": cost_currency}, retry)
    schedule.next_due = next_due_after_completion(schedule, log.performed_at)
    from .meters import completed_meter
    completed_meter(schedule, log.performed_at)
    schedule.save(update_fields=["next_due", "meter_started_at", "updated_at"])
    record(
        actor, "maintenance.schedule_completed",
        makerspace=machine.makerspace, target=schedule,
        meta={
            "log_id": log.pk,
            "anchor": schedule.anchor,
            "old_next_due": old_due.isoformat(),
            "new_next_due": schedule.next_due.isoformat(),
            "interval_days": schedule.interval_days,
        },
    )
    if set_idle:
        apply_idle_transition(machine, actor)
    notify_maintenance_lifecycle(
        schedule, "schedule_completed", log_id=log.pk
    )
    return log


def overdue_schedules(queryset=None, *, today=None, makerspace=None):
    queryset = queryset if queryset is not None else MaintenanceSchedule.objects.all()
    if today is None:
        # The space's own calendar day, not the server's (decision 220(d)).
        from apps.makerspaces.local_time import to_local
        today = to_local(makerspace, timezone.now()).date() if makerspace is not None else timezone.localdate()
    from .meters import due_queryset
    return due_queryset(queryset.filter(is_active=True), today).order_by(
        "next_due", "id",
    )


def _schedule_date(value):
    if isinstance(value, date) and not hasattr(value, "hour"):
        return value
    return clean_date(value)
