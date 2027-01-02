"""Whether a confirmed (or tentatively held) booking already occupies a window. Used by admission."""

from datetime import timedelta

from django.db.models import Q

from apps.bookings.models import Booking


def confirmed_overlap(space, starts_at, ends_at, *, exclude=None):
    # Both reservations carry the same space's before/after buffers. The summed
    # gap compares their occupied windows without backend-specific SQL arithmetic.
    gap = timedelta(minutes=space.buffer_before_minutes + space.buffer_after_minutes)
    from .event_holds import tentative_booking_ids  # decision 223 (m): a pending event venue holds its slot
    holds = list(tentative_booking_ids(space, starts_at, ends_at))
    if exclude is not None:
        # First request wins: two pending holds on one slot must not block each other's approval,
        # so a booking being admitted is blocked only by holds raised before it (lower id).
        holds = [pk for pk in holds if pk < exclude]
    queryset = Booking.objects.filter(
        Q(status=Booking.Status.CONFIRMED) | Q(pk__in=holds),
        space=space, starts_at__lt=ends_at + gap, ends_at__gt=starts_at - gap,
    )
    if exclude is not None:
        queryset = queryset.exclude(pk=exclude)
    return queryset.exists()
