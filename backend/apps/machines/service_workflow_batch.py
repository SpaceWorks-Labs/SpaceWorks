"""Batch start (#142 OQ-9): several queued jobs on one machine run (a plate or a sheet).

Each job still goes accepted -> in progress through `start` (its own consumable hold,
estimate snapshot, audit row and notice); the batch only lets them share the machine.
Completing a batch splits the run's actual time and material across its jobs in
proportion to each job's estimate, unless staff give the split themselves, then
completes each job through `complete`. Cancelling stays per job (staff only once
running), and the machine frees when the batch's last job ends.
"""

from django.utils.translation import gettext
from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.machines import role_scope
from apps.machines.job_policy import BATCH_START
from apps.machines.models import Machine, MachineJobBatch, MachineServiceRequest
from apps.makerspaces.guards import require_feature_locked

Status = MachineServiceRequest.Status


def start_batch(jobs, actor, *, machine_id, plans=None, note=""):
    """`plans`: {job_id: {estimated_minutes, consumable_pool_id, planned_grams|planned_quantity}}."""
    from apps.machines.service_workflow_start import start
    jobs = list(jobs)
    if len(jobs) < 2:
        raise ValidationError({"jobs": gettext("A batch needs at least two jobs.")})
    spaces = {job.makerspace_id for job in jobs}
    if len(spaces) != 1:
        raise ValidationError({"jobs": gettext("A batch runs in one makerspace.")})
    plans = plans or {}
    if set(plans) - {job.pk for job in jobs}:
        raise ValidationError({"plans": gettext("Enter plans only for jobs in this batch.")}, code="invalid")
    with transaction.atomic():
        space_id = spaces.pop()
        require_feature_locked(space_id, BATCH_START)
        machine = Machine.objects.filter(pk=machine_id, makerspace_id=space_id, is_active=True).first()
        if machine is None:
            raise ValidationError({"machine_id": gettext("Choose an active machine.")})
        batch = MachineJobBatch.objects.create(makerspace_id=space_id, machine=machine, started_by=actor,
                                               note=str(note or "")[:200])
        scope = role_scope.manage_scope_for(actor, space_id)
        started = [start(job, actor, scope, machine_id=machine.pk, batch=batch, **plans.get(job.pk, {}))
                   for job in sorted(jobs, key=lambda row: row.pk)]
        return batch, started


def _shares(jobs, total, overrides, field):
    minutes = field == "minutes"
    if minutes and (total is None or total < 0 or total != int(total)):
        raise ValidationError({"actual_minutes": gettext("Enter a nonnegative whole number of minutes.")}, code="invalid")
    if field in overrides:
        values = overrides[field]
        if total is None or set(values) != {job.pk for job in jobs} or sum(values.values()) != total:
            raise ValidationError({"splits": {field: gettext("Shares must cover each running job and add up to the total.")}},
                                  code="invalid")
        if minutes:
            minimum = int(total >= len(jobs))
            if any(value < minimum or value != int(value) for value in values.values()):
                raise ValidationError({"splits": {field: gettext("Give each job whole minutes and at least one when the run allows it.")}},
                                      code="invalid")
        return values
    if total is None:
        return {}
    scale = 1 if minutes else 100
    units = int(total * scale)
    weights = {job.pk: job.run_estimated_minutes or job.estimated_minutes or 1 for job in jobs}
    if minutes and units < len(jobs):
        # Give a minute to as many jobs as possible. Larger estimates get
        # priority, with primary key as the stable tie breaker.
        covered = set(sorted(weights, key=lambda pk: (-weights[pk], pk))[:units])
        return {pk: Decimal(int(pk in covered)) for pk in weights}
    whole = sum(weights.values())
    shares = {pk: divmod(units * weight, whole) for pk, weight in weights.items()}
    remainder = units - sum(part for part, _ in shares.values())
    extra = set(sorted(shares, key=lambda pk: (-shares[pk][1], pk))[:remainder])
    allocated = {pk: part + int(pk in extra) for pk, (part, _) in shares.items()}
    if minutes:
        # Preserve total time when enforcing the one-minute floor on the automatic split.
        for pk in [pk for pk, part in allocated.items() if part == 0]:
            donor = max((candidate for candidate, part in allocated.items() if part > 1),
                        key=lambda candidate: (allocated[candidate] * whole - units * weights[candidate], -candidate))
            allocated[donor] -= 1
            allocated[pk] = 1
    return {pk: Decimal(part) / scale for pk, part in allocated.items()}


def complete_batch(batch, actor, *, actual_minutes, actual_quantity=None, splits=None, pickup_location=""):
    """`splits`: optional {"minutes": {job_id: n}, "quantity": {job_id: q}} set by staff."""
    from apps.machines.service_workflow_actions import complete
    splits = splits or {}
    with transaction.atomic():
        lock_makerspace(batch.makerspace_id, role="write", no_key=True)
        # Completion and metering take FOR UPDATE on the same request rows.
        jobs = list(MachineServiceRequest.objects.select_for_update(of=("self",)).filter(
            batch=batch, status=Status.IN_PROGRESS,
        ).order_by("pk"))
        if not jobs:
            raise ValidationError({"batch": gettext("This batch has no running jobs.")})
        minutes = _shares(jobs, actual_minutes, splits, "minutes")
        quantities = _shares(jobs, actual_quantity, splits, "quantity")
        done = []
        for job in jobs:
            kwargs = {"actual_minutes": int(minutes[job.pk]), "consumptions": [], "pickup_location": pickup_location}
            if job.pk in quantities:
                legacy_gram_hold = job.run_consumable_pool_id and job.reserved_quantity is None
                key = "actual_grams" if legacy_gram_hold else "actual_quantity"
                kwargs[key] = quantities[job.pk]
            done.append(complete(job, actor, **kwargs))
        return done
