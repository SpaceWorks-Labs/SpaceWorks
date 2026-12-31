"""Venue fees that drop out of the retry pass because their event is over (N1).

The pass only picks up published events that have not ended. A fee left behind is money the space
is owed, so its event-money staff are told: one notice each, or one summary when a space has more
than `BUNDLE_OVER`. The rows are marked blocked in the same transaction, which keeps them out of
later passes without a new field; "once" also survives a later save, through the audit row.

One space's fees are read in one go (not in `limit` batches), so a backlog makes one summary.
"""

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from apps.payments.availability import charge_tracking_enabled

from .models import Event
from .models_booking_decision import EventBookingDecision
from .models_venue_fees import EventVenueFee
from .venue_fee_notice import notify_stopped, notify_stopped_many

CODE = "event_over"
ACTION = "event.venue_fee_charge_failed"
BUNDLE_OVER = 5


@transaction.atomic
def stop_over_events(space, *, before, now):
    if not charge_tracking_enabled(space, "events"):
        return
    over = Q(event__status=Event.Status.COMPLETED) | Q(event__status=Event.Status.PUBLISHED, event__ends_at__lte=now)
    rows = EventVenueFee.objects.filter(
        over, makerspace=space, status=EventVenueFee.Status.CONFIGURED, charge_retry_blocked=False,
        updated_at__lt=before,
    )
    if not rows.exists():
        return
    lock_makerspaces((space.pk,), role="write")
    fees = list(rows.select_for_update(of=("self",)).select_related("event", "makerspace").annotate(
        by_booking=Exists(EventBookingDecision.objects.filter(event_id=OuterRef("event_id"))),
    ).order_by("-event__ends_at", "-pk"))
    priced = _owed(space, fees)
    told = set(AuditLog.objects.filter(
        makerspace_id=space.pk, action=ACTION, meta__code=CODE, target_id__in=[str(row.pk) for row, _ in priced],
    ).values_list("target_id", flat=True))
    _mark(space, [row.pk for row, _ in priced], CODE)
    _mark(space, [row.pk for row in fees if row.pk not in {fee.pk for fee, _ in priced}], "")
    fresh = [(row, quote) for row, quote in priced if str(row.pk) not in told]
    for row, _quote in fresh:
        record(None, ACTION, makerspace=space, target=row,
               meta={"event_id": row.event_id, "code": CODE, "retry_blocked": True})
    if len(fresh) > BUNDLE_OVER:
        notify_stopped_many(space, fresh)
        return
    for row, _quote in fresh:
        notify_stopped(row, completed=row.event.status == Event.Status.COMPLETED)


def _owed(space, fees):
    """`(fee, quote)` for each fee the space is owed; the quote is None where the price is unreadable.

    One rate card for all of them, so the number of queries does not grow with the number of fees.
    """
    from apps.payments.models_pricing import PriceOverride
    from apps.payments.pricing.resolver import quote, rate_card

    card = rate_card(space, "events")
    card.prefetch(PriceOverride.TargetType.BOOKABLE_SPACE, [row.room_id for row in fees])
    owed = []
    for row in fees:
        if row.by_booking:
            continue  # the booking owns this charge
        try:
            price = quote(space, "events", row.event, params={"venue_fee": row}, discounts=False, card=card)
        except Exception:  # an unreadable price is not a free one
            price = None
        if price is None or price.total > 0:
            owed.append((row, price))
    return owed


def _mark(space, pks, error):
    if pks:
        EventVenueFee.objects.filter(makerspace=space, pk__in=pks).update(
            charge_retry_blocked=True, last_charge_error=error, updated_at=timezone.now())
