"""The accepted -> in_progress transition, split out of service_workflow_actions.

Every lock is ``no_key=True, of=("self",)``: FOR NO KEY UPDATE still serializes workflow
writers (it conflicts with itself and with FOR UPDATE) but never with the FOR KEY SHARE
locks a concurrent commit's deferred foreign-key checks take; a joined or plain FOR UPDATE
deadlocked start/submit/cancel against the device printer adapter.

Lock order (C1/C13/C15): write fence -> request -> scope (pooled queue row, or the
bucket's own machine) -> chosen machine(s) in id order -> custom type -> consumable pool. The queue's
in-progress count is read BEFORE locking the chosen machine and without a row lock:
every entry into in_progress already holds the queue lock, so it can only over-count.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.machines.job_money_gate import require_runnable
from apps.machines import role_scope
from apps.machines.models import Machine, MachineConsumablePool, MachineServiceRequest, MachineType, ServiceQueue
from apps.machines.service_errors import ServiceConsumptionInvalid, ServiceMachineUnavailable
from apps.machines.service_workflow_helpers import (
    _assert_request_write_allowed,
    _audit_transition,
    _locked_request,
    _minutes,
    _notify_after_commit,
    _require_available,
    _require_edge,
    _require_module,
    _require_printer_start_inputs,
)


def _first_free(locked, queue, candidate_scope):
    """FIRST_IDLE in id order, falling through a machine that is locked out, booked by someone
    else or in a live session to its free sibling: those block THAT machine, never the whole
    queue (machines audit 0.12.0). Locks stay in id order. With no free machine the first idle
    one is returned, so the caller's checks raise their usual typed refusal."""
    from apps.machines.booking_gate import live_bookings
    from apps.machines.lockout import blocking_schedules
    from apps.machines.tagout import open_tagout
    person, skipped, first = locked.member_id or locked.requester_id, [], None
    while True:
        machine = Machine.objects.select_for_update(no_key=True, of=("self",)).select_related("makerspace", "machine_type").filter(
            candidate_scope,
            makerspace_id=locked.makerspace_id, machine_type_id=queue.machine_type_id,
            is_active=True, status=Machine.Status.IDLE,
        ).exclude(pk__in=skipped).order_by("id").first()
        if machine is None:
            return first
        first = first or machine
        booked = live_bookings(machine)
        if not (blocking_schedules(machine) or open_tagout(machine) or _in_session(machine)
                or (booked is not None and booked.exclude(member_id=person).exists())):
            return machine
        skipped.append(machine.pk)


def _in_session(machine):
    """A live member/staff session or an open supervised session holds the machine (device
    sessions are the job's own run and never block it)."""
    from apps.machines.models import MachineSession
    from apps.machines.supervised import open_session_for
    return (MachineSession.objects.filter(machine_id=machine.pk, ended_at__isnull=True)
            .exclude(source=MachineSession.Source.DEVICE).exists() or open_session_for(machine) is not None)


def _choose_machine(locked, queue, candidate_scope, machine_id):
    if machine_id is None and queue and queue.allocation_policy == ServiceQueue.AllocationPolicy.FIRST_IDLE:
        return _first_free(locked, queue, candidate_scope)
    if machine_id is None:
        raise ServiceMachineUnavailable("A machine is required to start service.")
    if not locked.queue_id:
        # C15: the bucket's own machine (its scope lock) and the chosen one, in id order.
        chosen = None
        for pk in sorted({locked.bucket.machine_id, machine_id}):
            rows = Machine.objects.select_for_update(no_key=True, of=("self",)).select_related("makerspace", "machine_type").filter(pk=pk)
            if pk == machine_id:
                chosen = rows.filter(candidate_scope).first()
            else:
                rows.first()
        return chosen
    return Machine.objects.select_for_update(no_key=True, of=("self",)).select_related("makerspace", "machine_type").filter(
        candidate_scope, pk=machine_id,
    ).first()


def _require_machine_free(locked, machine, batch):
    """One running job per machine, except the jobs of ONE batch run (#142 OQ-9)."""
    others = MachineServiceRequest.objects.filter(
        assigned_machine_id=machine.pk, status=MachineServiceRequest.Status.IN_PROGRESS,
    ).exclude(pk=locked.pk)
    if batch is None:
        _require_available(machine)
        if others.exists() or _in_session(machine):
            # C8: a coherent in-progress row governs availability whatever the flag says; a live
            # member or supervised session holds the machine the same way (audit 0.12.0).
            raise ServiceMachineUnavailable("Machine is not available for service requests.")
        return
    if (not machine.is_active or batch.machine_id != machine.pk
            or _in_session(machine) or others.exclude(batch_id=batch.pk).exists()):
        raise ServiceMachineUnavailable("Machine is not available for this batch.")
    if machine.status != Machine.Status.RUNNING:
        _require_available(machine)


def _start_pool(locked, pool_id):
    if pool_id is None:
        return None
    pool = MachineConsumablePool.objects.filter(pk=pool_id, makerspace_id=locked.makerspace_id).first()
    if pool is None:
        raise ValidationError({
            "consumable_pool": gettext("Choose a consumable pool in this makerspace."),
            "code": "invalid_consumable_pool",
        })
    return pool


def start(service_request, actor, machine_scope, *, machine_id=None, estimated_minutes=None, consumable_pool_id=None, planned_grams=None, planned_quantity=None, batch=None):
    with transaction.atomic():
        _assert_request_write_allowed(service_request)
        locked = _locked_request(service_request)
        _require_module(locked.makerspace)
        _require_edge(locked, MachineServiceRequest.Status.IN_PROGRESS)
        require_runnable(locked)
        queue = None
        if locked.queue_id:
            queue = ServiceQueue.objects.select_for_update(no_key=True, of=("self",)).select_related("makerspace", "machine_type").get(pk=locked.queue_id)
            locked.queue = queue
            if queue.capacity is not None:
                active = MachineServiceRequest.objects.filter(
                    queue_id=queue.pk, status=MachineServiceRequest.Status.IN_PROGRESS).count()
                if active >= queue.capacity:
                    raise ServiceMachineUnavailable("Service queue capacity has been reached.")
        candidate_scope = role_scope.scope_q_for(
            machine_scope,
            machine_id_paths=("pk",),
            type_id_paths=("machine_type_id",),
        )
        if machine_id is None and locked.preassigned_machine_id:
            machine_id = locked.preassigned_machine_id
        machine = _choose_machine(locked, queue, candidate_scope, machine_id)
        if machine is None or machine.makerspace_id != locked.makerspace_id:
            raise ServiceMachineUnavailable("Machine is not available for this service request.")
        if locked.queue_id and machine.machine_type_id != queue.machine_type_id:
            raise ServiceMachineUnavailable("Machine is not compatible with this service queue.")
        if locked.bucket_id and machine.machine_type_id != locked.bucket.machine.machine_type_id:
            raise ValidationError({
                "machine_id": gettext("Choose a machine of the same type as the original machine."),
                "code": "machine_type_mismatch",
            })
        _require_machine_free(locked, machine, batch)
        if not machine.machine_type.is_builtin:
            # A custom metering-unit edit must serialize even with unpooled starts.
            machine.machine_type = MachineType.objects.select_for_update(no_key=True).get(pk=machine.machine_type_id)
        from apps.machines.booking_gate import check as booking_check
        from apps.machines.lockout import require_not_locked_out
        require_not_locked_out(machine)
        booking_check(machine, locked.member_id or locked.requester_id, purpose="service")
        if estimated_minutes is not None:
            locked.estimated_minutes = _minutes(estimated_minutes, "estimated_minutes")
        pool = _start_pool(locked, consumable_pool_id)
        _require_printer_start_inputs(locked, machine, consumable_pool_id, planned_grams)
        if pool is not None or planned_grams is not None or planned_quantity is not None:
            if pool is None or (planned_grams is None) == (planned_quantity is None):
                raise ServiceConsumptionInvalid("A consumable pool and exactly one planned quantity must be supplied together.")
            from apps.machines.consumable_stock import return_before_run
            return_before_run(locked, actor, pool)
            from apps.machines.service_consumable_pools import reserve_for_request
            try:
                reserve_for_request(locked, actor, pool=pool, planned_grams=planned_grams,
                                    planned_quantity=planned_quantity, machine=machine)
            except ValidationError as exc:
                if isinstance(exc.detail, dict) and "consumable_pool" in exc.detail:
                    raise ValidationError({**exc.detail, "code": "invalid_consumable_pool"}) from exc
                raise
            locked.refresh_from_db()
        locked.assigned_machine, locked.status, locked.handled_by, locked.started_at = machine, MachineServiceRequest.Status.IN_PROGRESS, actor, timezone.now()
        locked.batch = batch
        locked.run_machine_name = machine.name
        model_limit = MachineServiceRequest._meta.get_field("run_machine_model").max_length
        locked.run_machine_model = str((machine.type_payload or {}).get("model", ""))[:model_limit]
        locked.run_estimated_minutes = locked.estimated_minutes
        locked.run_planned_grams = locked.planned_grams
        if locked.run_consumable_pool_id:
            pool = locked.run_consumable_pool
            label_limit = MachineServiceRequest._meta.get_field("run_consumable_label").max_length
            locked.run_consumable_label = pool.label[:label_limit]
            locked.run_consumable_material, locked.run_consumable_color = pool.material, pool.color
        locked.save(update_fields=["assigned_machine", "batch", "status", "handled_by", "started_at", "estimated_minutes", "run_machine_name", "run_machine_model", "run_consumable_label", "run_consumable_material", "run_consumable_color", "run_estimated_minutes", "run_planned_grams", "updated_at"])
        if machine.status != Machine.Status.RUNNING:
            from apps.machines.status_tracking import change_status
            change_status(machine, Machine.Status.RUNNING, source="service_start", actor=actor)
        _audit_transition(actor, locked, "assigned", extra={"machine_id": machine.pk})
        _audit_transition(actor, locked, "started")
        from apps.machines.service_queue_notices import initiator_for, reevaluate_head, reserve_milestone
        reserve_milestone(locked, "started", initiator=initiator_for(actor))
        reevaluate_head(locked, initiator=initiator_for(actor))
        _notify_after_commit(locked, "started")
        return locked
