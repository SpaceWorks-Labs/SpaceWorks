"""Staff "Send reminder" for overdue loans (decision 2131, persona-fx-lending F9).

Same notification path as the scheduled reminder (`notifications.notify_return_due`), at most one manual reminder
that reaches the borrower per loan per 24 hours, and one `request.return_reminder_attempted` audit row per loan with
the staff actor.
"""
from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.hardware_requests import notifications
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.hardware_requests.manual_reminder_outcome import SENT, WAITING, send_state, unreachable_reason
from apps.hardware_requests.models import HardwareRequest

ACTION = "request.return_reminder_attempted"
MANUAL_WINDOW = timedelta(hours=24)


class ReminderTooSoon(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "reminder_recent"

    def __init__(self, request_ids):
        message = gettext("A reminder was sent, or is waiting to be sent, in the last 24 hours for: {ids}.")
        super().__init__({"detail": message.format(ids=", ".join(f"#{pk}" for pk in request_ids)),
                          "code": "reminder_recent", "request_ids": request_ids})


def recently_reminded(makerspace, request_ids, now):
    """Loan ids a STAFF reminder reached, or will reach, inside the window (scheduled ones have no actor)."""
    return sorted(int(pk) for pk in AuditLog.objects.filter(
        makerspace=makerspace, action=ACTION, target_type=HardwareRequest._meta.label_lower,
        target_id__in=[str(pk) for pk in request_ids], actor__isnull=False, created_at__gte=now - MANUAL_WINDOW,
        meta__queued=True,  # an attempt that reached nobody does not start the wait
    ).values_list("target_id", flat=True).distinct())


def send_manual_reminders(actor, makerspace, rows, request_ids):
    """`rows` is the actor's RBAC-scoped request queryset; every id must be an active loan in `makerspace`."""
    ids = sorted(set(request_ids))
    now = timezone.now()
    with transaction.atomic():
        lock_makerspace(makerspace.pk, role="write")
        loans = list(rows.select_for_update().filter(
            makerspace=makerspace, pk__in=ids, status__in=ACTIVE_LOAN_STATUSES,
        ).order_by("pk"))
        if len(loans) != len(ids):
            raise NotFound()
        if recent := recently_reminded(makerspace, ids, now):
            raise ReminderTooSoon(recent)
        attempts = []
        for loan in loans:
            # Each staff send is its own intent (never the scheduled ladder's keys). The 24-hour cooldown above,
            # checked under the space lock, is what stops a double click or a replay sending twice.
            send_id = uuid4().hex
            queued = notifications.notify_return_due(loan, send_id=send_id)
            attempts.append((loan, send_id, bool(queued)))
            # Literal action, so the audit explorer can show its metadata (persona-fx-lending-r3 F4); equals ACTION.
            audit.record(actor, "request.return_reminder_attempted", makerspace=makerspace, target=loan, meta={
                "queued": bool(queued), "retry_at": None,
                "return_due_at": loan.return_due_at.isoformat() if loan.return_due_at else None,
            })
    # Read after the commit: inline delivery has run by now, a worker's may not have.
    result = {"sent": [], "waiting": [], "not_sent": [], "reasons": {}}
    for loan, send_id, queued in attempts:
        state = send_state(makerspace.pk, send_id) if queued else None
        if state == SENT:
            result["sent"].append(loan.pk)
        elif state == WAITING:
            result["waiting"].append(loan.pk)
        else:
            result["not_sent"].append(loan.pk)
            result["reasons"][str(loan.pk)] = unreachable_reason(loan)
    return result
