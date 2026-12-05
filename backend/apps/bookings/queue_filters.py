"""Filters for the cross-space bookings queue (DEEP-UX-4): time windows, search and status counts.

The queue view stays thin: it scopes rows to the spaces the actor manages reservations for, then
these narrow them. Counts are taken BEFORE the status filter so every queue tab shows its size.
"""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.core.ascii_int import ascii_int
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import Makerspace

from .models import Booking


def queue_window(rows, makerspace_id, window):
    """`upcoming` = not yet over, `past` = already over, `today` = overlaps the space's local day."""
    if not window:
        return rows
    now = timezone.now()
    if window == "upcoming":
        return rows.filter(ends_at__gte=now)
    if window == "past":
        return rows.filter(ends_at__lt=now)
    space = Makerspace.objects.get(pk=makerspace_id)
    day = to_local(space, now).date()
    start = local_day_bounds(space, day)[0]
    end = local_day_bounds(space, day + timedelta(days=1))[0]  # next LOCAL midnight (DST-safe)
    return rows.filter(starts_at__lt=end, ends_at__gte=start)


def queue_search(rows, term, *, include_email=False):
    """Booking number, or the linked member's username, name or (only for a viewer who may see emails) email.
    Booker contact is encrypted, so it is not searchable."""
    term = (term or "").strip()
    if not term:
        return rows
    match = (Q(member__username__icontains=term) | Q(member__first_name__icontains=term)
             | Q(member__last_name__icontains=term))
    if include_email:
        match |= Q(member__email__icontains=term)
    if (number := ascii_int(term.lstrip("#"))) is not None:
        match |= Q(pk=number)
    return rows.filter(match)


def queue_status_counts(rows):
    counts = {row["status"]: row["n"] for row in rows.order_by().values("status").annotate(n=Count("id"))}
    return {value: counts.get(value, 0) for value in Booking.Status.values}
