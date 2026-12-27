"""Tell staff when an automatic power off did not happen (decision 2395): the machine may still be running.

Asked by the safety sweep, outside the power off's own transaction, so a notice never blocks or undoes a retry.
"""
from datetime import timedelta

from django.db import transaction

from apps.devices.adapter_notifications import notify_power_off_failed
from apps.devices.models import AdapterCommand
from apps.operations.sweep_isolation import keep_going

RECENT = timedelta(days=1)
Status = AdapterCommand.Status


def warn(binding, check, now):
    with keep_going("devices.adapter_off_alert", binding_id=str(binding.pk), step="off_alert"), transaction.atomic():
        check(binding, now)


def _power(binding):
    return AdapterCommand.objects.filter(binding=binding, capability="control", command="power")


def check_last_off(binding, now):
    """The last automatic power off that has an outcome failed, expired or ran out unanswered.

    A retry still on its way does not hide the one before it, so a notice that could not be sent goes out then."""
    for last in _power(binding).order_by("-created_at", "-id")[:2]:
        if last.params.get("on") is not False or last.created_by_id is not None:
            return False  # a person's own power off shows its result on their screen
        if last.status not in (Status.QUEUED, Status.LEASED) or last.expires_at <= now:
            break
    else:
        return False
    if last.status == Status.SUCCEEDED or last.created_at < now - RECENT:
        return False
    status = binding.status
    if status.payload.get("power") == "off" and status.observed_at > last.created_at:
        return False
    return tell_staff(binding, now)


def tell_staff(binding, now):
    """One notice until a power off succeeds, or the machine is seen switched on again after being off."""
    if binding.makerspace.lifecycle_state == binding.makerspace.LifecycleState.SUSPENDED:
        return False  # staff notices stop in a paused space; none is recorded, so it can still go out later
    done = (_power(binding).filter(params__on=False, status=Status.SUCCEEDED)
            .order_by("-completed_at", "-id").values_list("pk", flat=True).first())
    status = getattr(binding, "status", None)
    switched_on = status.payload.get("switched_on_at") if status is not None else None
    return notify_power_off_failed(binding, f"{done}:{switched_on}", now)
