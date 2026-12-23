"""Overdue time a renewal must not forgive (persona-fx-lending F14).

A renewal now extends from max(old due, renewal time), so the late fee at return cannot see the days a loan was
already overdue when it was renewed. Each `request.renewed` audit row keeps the old due date, the renewal's own new
due date and the renewal time; those overdue stretches are added back to the fee's day count.
"""
from django.utils.dateparse import parse_datetime


def overdue_renewal_periods(request):
    """`[(old_due, end)]` for every renewal made after the loan was already due."""
    from apps.audit.models import AuditLog

    rows = AuditLog.objects.filter(
        makerspace_id=request.makerspace_id, action="request.renewed",
        target_type=request._meta.label_lower, target_id=str(request.pk),
    ).order_by("created_at").values_list("created_at", "meta")
    return renewal_stretches(rows)


def renewal_stretches(rows):
    """Each stretch ends at the renewal time or at that renewal's new due date, whichever is EARLIER
    (persona-fx-lending-r2 F6): a renewal written before F14 (`new = old due + days`) or clamped by a guest pass can set
    a new due date before the renewal moment, and those days are already counted by the next period."""
    periods = []
    for renewed_at, meta in rows:
        old = parse_datetime(str((meta or {}).get("old_return_due_at") or ""))
        new = parse_datetime(str((meta or {}).get("return_due_at") or ""))
        end = min(renewed_at, new) if new is not None else renewed_at
        if old is not None and end > old:
            periods.append((old, end))
    return periods
