"""What a finished or failed run records about its use, split out of service_workflow_actions."""

from apps.machines.metering import MeteringUnit


def record_profile(locked, actor, entries, *, enforce_required):
    """Decision 341: the type's profile consumables, recorded by staff; required ones gate completion."""
    from apps.machines import consumable_usage
    if entries:
        consumable_usage.record_actuals(locked, actor, entries, source="staff")
    if enforce_required:
        consumable_usage.require_required(locked)


def measure_unpooled(job, *, actual_quantity, actual_grams):
    if actual_quantity is None and actual_grams is None:
        return
    from apps.machines.service_metering import _quantity, _unit
    job.metering_unit = _unit(job, job.assigned_machine)
    if actual_quantity is not None:
        job.actual_consumed_quantity = _quantity(actual_quantity, "actual_quantity")
    if actual_grams is not None:
        job.actual_consumed_grams = _quantity(actual_grams, "actual_grams")
    if job.metering_unit == MeteringUnit.WEIGHT:
        if actual_quantity is None:
            job.actual_consumed_quantity = job.actual_consumed_grams
        if actual_grams is None:
            job.actual_consumed_grams = job.actual_consumed_quantity
