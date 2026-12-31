"""Venue fees that drop out of the retry pass because their event is over (N1).

The pass only picks up published events that have not ended. A fee left behind is money the space
is owed, so its event-money staff are told once. The row is marked blocked, which keeps it out of
later passes without a new field; "once" also survives a later save, through the audit row.
"""

from django.db import transaction
from django.db.models import Q

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from apps.payments.availability import charge_tracking_enabled

from .models import Event
from .models_booking_decision import EventBookingDecision
from .models_venue_fees import EventVenueFee
from .venue_fee_notice import notify_stopped

CODE = "event_over"
ACTION = "event.venue_fee_charge_failed"


def stop_over_events(space, *, before, now, limit):
    if not charge_tracking_enabled(space, "events"):
        return
    over = Q(event__status=Event.Status.COMPLETED) | Q(event__status=Event.Status.PUBLISHED, event__ends_at__lte=now)
    fees = EventVenueFee.objects.filter(
        over, makerspace=space, status=EventVenueFee.Status.CONFIGURED, charge_retry_blocked=False,
        updated_at__lt=before,
    ).order_by("updated_at", "pk")[:limit]
    for fee in fees:
        _stop(fee)


def _owed(row):
    from .venue_fees import venue_quote

    if EventBookingDecision.objects.filter(event_id=row.event_id).exists():
        return False  # the booking owns this charge
    try:
        return venue_quote(row.event, row).total > 0
    except Exception:  # an unreadable price is not a free one
        return True


@transaction.atomic
def _stop(fee):
    lock_makerspaces((fee.makerspace_id,), role="write")
    row = EventVenueFee.objects.select_for_update().filter(
        pk=fee.pk, makerspace_id=fee.makerspace_id, status=EventVenueFee.Status.CONFIGURED,
        updated_at=fee.updated_at,
    ).first()
    if row is None:
        return
    owed = _owed(row)
    told = AuditLog.objects.filter(makerspace_id=row.makerspace_id, action=ACTION, target_id=str(row.pk),
                                   meta__code=CODE).exists()
    row.charge_retry_blocked = True
    row.last_charge_error = CODE if owed else ""
    row.save(update_fields=["charge_retry_blocked", "last_charge_error", "updated_at"])
    if not owed or told:
        return
    record(None, ACTION, makerspace=row.makerspace, target=row,
           meta={"event_id": row.event_id, "code": CODE, "retry_blocked": True})
    notify_stopped(row, completed=row.event.status == Event.Status.COMPLETED)
