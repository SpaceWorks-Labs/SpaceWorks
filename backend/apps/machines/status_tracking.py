"""A status transition and its measured event commit together under the machine lock."""

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from .models_tracking import MachineStatusEvent


def assigned_jobs(machine):
    return machine.assigned_service_requests.filter(makerspace_id=machine.makerspace_id)


def require_no_running_job(machine):
    from .models import MachineServiceRequest

    if assigned_jobs(machine).filter(status=MachineServiceRequest.Status.IN_PROGRESS).exists():
        raise ValidationError({
            "status": gettext("Finish the running job before changing this machine's status."),
            "code": "machine_job_in_progress",
        })


@transaction.atomic
def change_status(machine, status, *, source, actor=None, extra_fields=(), reason="", expected_back_at=None):
    """Returns the bookings inside the outage when the machine is now out of service, else []."""
    lock_makerspaces((machine.makerspace_id,), role="write")
    # Read the previous status under the same lock as the workflow. This serializes
    # the downtime ledger while remaining compatible with deferred FK checks.
    previous = type(machine).objects.select_for_update(no_key=True).values_list("status", flat=True).get(
        pk=machine.pk, makerspace_id=machine.makerspace_id,
    )
    machine.status = status
    machine.save(update_fields=["status", "updated_at", *extra_fields])
    if previous == status:
        return []
    event = MachineStatusEvent.objects.create(
        makerspace_id=machine.makerspace_id, machine=machine,
        from_status=previous, to_status=status, source=source,
    )
    record(actor, "machine.status_changed", makerspace=machine.makerspace, target=machine,
           meta={"old": previous, "new": status, "source": source})
    # persona-fx-machines F1/F3: sessions, bookers and booking staff, for every caller. Before
    # `track`, which closes the downtime row whose expected-back bounds the "back" notice.
    from .out_of_service import on_status_change
    bookings = on_status_change(machine, previous, status, actor=actor, event=event,
                                expected_back_at=expected_back_at)
    from .downtime import track
    track(machine, previous, status, actor=actor, reason=reason, expected_back_at=expected_back_at)
    return bookings
