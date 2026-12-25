"""The one way a waiting ticket offer ends without being taken: its emailed link stops working for good."""
from django.utils import timezone

from apps.audit.services import record

from .models_transfers import EventTicketTransfer


def close_waiting_offer(registration, *, actor):
    """Close the offer still waiting on this place, if there is one. The caller holds the event and registration locks.

    `cancel_transfer` calls it for the holder. `credentials.workflow.revoke_locked` calls it whenever the place itself
    ends, and `attendance_confirmation.clear_for_new_place` when an ended place is taken again: the row and its holder
    are the same then, so an old link would hand over the new place (screens-05-r3 F1).
    """
    transfer = EventTicketTransfer.objects.select_for_update().filter(registration=registration, status="pending").first()
    if transfer is None:
        return None
    transfer.status, transfer.decided_at = EventTicketTransfer.Status.CANCELLED, timezone.now()
    transfer.save(update_fields=["status", "decided_at"])
    record(actor, "event.ticket_transfer_cancelled", makerspace=registration.event.makerspace, target=registration,
           meta={"registration_id": registration.pk, "transfer_id": transfer.pk})
    return transfer
