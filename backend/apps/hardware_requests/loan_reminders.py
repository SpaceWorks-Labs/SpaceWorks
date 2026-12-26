"""Loan ladder source for F1. No addresses or payloads persist in schedule rows."""

from django.utils.translation import gettext
from datetime import timedelta

from itertools import islice

from apps.accounts import rbac
from apps.hardware_requests.models import HardwareRequest
from apps.integrations.notify import NotificationResult
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


def _rows(model, makerspace):
    return rbac.scope_for_scheduled_work(model.objects.all(), makerspace_id=makerspace.pk)


def _subject(loan):
    # A new due date is a new occurrence. Old claims never become retryable.
    return f"{loan.pk}:{loan.return_due_at.isoformat()}"


def _offsets(policy, kind):
    if kind == "escalation":
        return (policy.loan_escalate_overdue_days * 86400,) if policy.loan_escalate_overdue_days else ()
    return tuple(hour * 3600 for hour in policy.loan_reminder_offsets_hours)


def _discover(makerspace, now, limit, local_tz, *, kind, source):
    if limit <= 0:
        return
    policy = _rows(MakerspaceLoanPolicy, makerspace).first()
    if policy is None:
        return
    offsets = _offsets(policy, kind)
    if not offsets:
        return
    rows = _rows(HardwareRequest, makerspace).filter(
        status__in=ACTIVE_LOAN_STATUSES, return_due_at__isnull=False,
        return_due_at__lte=now - timedelta(seconds=min(offsets)),
    ).order_by("return_due_at", "pk")
    count = 0
    # Fetch claim tombstones by page, rather than one query per old loan.
    # Completed older subjects must not crowd out later eligible borrowers.
    iterator = rows.iterator(chunk_size=200)
    while page := list(islice(iterator, 200)):
        from apps.operations.cloud_jobs import bounded
        bounded.check()
        completed = {}
        for subject, offset in _rows(ReminderSchedule, makerspace).filter(
            source=source, subject__in=[_subject(loan) for loan in page], kind=kind,
        ).exclude(state=ReminderSchedule.State.PENDING).values_list("subject", "offset_seconds"):
            completed.setdefault(subject, set()).add(offset)
        for loan in page:
            subject = _subject(loan)
            eligible = tuple(offset for offset in offsets
                             if offset not in completed.get(subject, ())
                             and loan.return_due_at + timedelta(seconds=offset) <= now)
            # A legacy overdue reminder proves the zero-offset delivery already ran.
            if kind == "borrower" and loan.return_reminder_sent_at:
                eligible = tuple(offset for offset in eligible if offset != 0)
            if eligible:
                yield ReminderSubject(subject, kind, loan.return_due_at, eligible)
                count += 1
                if count >= limit:
                    return


def discover_borrower(makerspace, now, limit, local_tz):
    return _discover(makerspace, now, limit, local_tz, kind="borrower", source="loans.return")


def discover_escalation(makerspace, now, limit, local_tz):
    return _discover(makerspace, now, limit, local_tz, kind="escalation", source="loans.escalation")


def _current(makerspace, reminder, now=None):
    policy = _rows(MakerspaceLoanPolicy, makerspace).first()
    if policy is None or reminder.offset_seconds not in _offsets(policy, reminder.kind):
        return None
    request_id = reminder.subject.partition(":")[0]
    loan = _rows(HardwareRequest, makerspace).select_related("requester").filter(
        pk=request_id, status__in=ACTIVE_LOAN_STATUSES, return_due_at=reminder.due_at,
    ).first()
    if loan is None or _subject(loan) != reminder.subject:
        return None
    if reminder.kind == "borrower" and reminder.offset_seconds == 0 and loan.return_reminder_sent_at:
        return None
    # After a pause several steps are due together: only the latest one is sent (decision 2398).
    if now is not None and any(offset > reminder.offset_seconds and loan.return_due_at + timedelta(seconds=offset) <= now
                               for offset in _offsets(policy, reminder.kind)):
        return None
    return loan


def reminder_line(loan, now, local_tz):
    """One whole translatable sentence per variant, naming the items, with the date in the ACTIVE locale's format."""
    from apps.makerspaces.local_time import clock_text

    due = clock_text(local_tz, loan.return_due_at)
    items = ", ".join(item.product.name for item in loan.items.select_related("product").order_by("product__name"))
    if now > loan.return_due_at:
        return gettext("Request #{pk} ({items}) is overdue. It was due back {due}.").format(pk=loan.pk, items=items, due=due)
    return gettext("Request #{pk} ({items}) is due back {due}.").format(pk=loan.pk, items=items, due=due)


def build_reminder(makerspace, reminder, now, local_tz):
    from config.locale_resolution import override_for

    loan = _current(makerspace, reminder, now)
    if loan is None:
        return None
    overdue = now > loan.return_due_at
    # The borrower's line is read by the borrower: their language, else the space's (decision 2131).
    with override_for(user=None if reminder.kind == "escalation" else loan.requester, makerspace=makerspace.pk):
        title = str(gettext("Overdue loan escalation") if reminder.kind == "escalation"
                    else gettext("Loan return reminder"))
        body = str(reminder_line(loan, now, local_tz))
    return ReminderMessage(
        title=title, event="loan.overdue_escalated" if reminder.kind == "escalation" else "loan.return_reminder",
        body=body, level="warning" if overdue else "info",
    )


def dispatch_reminder(makerspace, reminder, message, now, local_tz):
    from apps.hardware_requests.loan_reminder_notifications import deliver_loan_reminder

    # Revalidate after the shared source gate too, just before outbound delivery.
    loan = _current(makerspace, reminder, now)
    if loan is None:
        return NotificationResult(scheduled=False)
    result = deliver_loan_reminder(makerspace, loan, reminder, message, local_tz)
    # Escalations already reserve staff-only envelopes. A legacy feed mirror
    # would create a second staff alert outside that source-backed identity.
    if reminder.kind == "borrower" and reminder.offset_seconds == 0 and result and result.scheduled:
        _rows(HardwareRequest, makerspace).filter(pk=loan.pk, return_due_at=reminder.due_at).update(
            return_reminder_sent_at=now,
        )
    if result is None:
        # The claim remains permanent even when delivery fails. Preserve that
        # at-most-once rule, but expose the failure to F1 instead of recording success.
        # None means the adapter itself failed and rolled back its savepoint.
        raise RuntimeError("Loan reminder delivery failed.")
    return result


LOAN_REMINDER_SOURCES = (
    ReminderSource("loans.return", "request_workflow", discover_borrower, build_reminder,
                   dispatch=dispatch_reminder, requires_notifications=False),
    ReminderSource("loans.escalation", "request_workflow", discover_escalation, build_reminder,
                   dispatch=dispatch_reminder),
)
