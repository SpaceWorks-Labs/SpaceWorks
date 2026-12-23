"""Mail held while a space was paused is sent once the pause ends (#185(1), #195).

A paused space's delivery task refuses before it claims the row (the source gate), so
the EmailLog stays PENDING: held, not dropped. The free profile's drain picks such rows
up on its own; the full profile enqueued each row exactly once, so nothing would retry
it. Unpausing therefore re-enqueues the space's held rows after the commit. Quiet-hours
and digest deferrals (``error`` = ``deferred:...``) keep their own release reminder.

Archiving is different: nobody expects old mail when a space returns months later. Whatever
still waits then, deferrals included, is cancelled with the reason ``space_archived`` in the
same transaction (decision 2209), and unarchiving cancels anything stranded in between.
"""
import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit

logger = logging.getLogger(__name__)

ARCHIVED_REASON = "space_archived"


def held_mail_ids(makerspace_id, *, now=None):
    from apps.integrations.models import EmailLog
    now = now or timezone.now()
    rows = (EmailLog.objects.filter(makerspace_id=makerspace_id, status=EmailLog.Status.PENDING,
                                    email_retryable=True)
            .filter(Q(email_retry_at__isnull=True) | Q(email_retry_at__lte=now))
            .exclude(error__startswith="deferred:"))
    return list(rows.order_by("pk").values_list("pk", flat=True).iterator(chunk_size=5000))


def release_held_mail(makerspace_id):
    """Queue the held rows after the unpause commits; returns how many were found."""
    ids = held_mail_ids(makerspace_id)

    def enqueue():
        from apps.integrations.dispatch_outbox import _enqueue
        for pk in ids:
            try:
                _enqueue(pk)
            except Exception:
                logger.exception("space_control_held_mail_enqueue_failed", extra={"email_log_id": pk})

    if ids:
        transaction.on_commit(enqueue)
    return len(ids)


def cancel_held_mail(space, actor):
    """Retire the space's unsent mail; the caller holds the space lock. Returns the count."""
    from apps.integrations.delivery_lease import new_token
    from apps.integrations.models import EmailLog
    # ``space_suspended`` rows are ticket invites refused by the pause and waiting for its end. A
    # non-retryable pending row may already have been accepted, so it stays for reconciliation.
    waiting = Q(status=EmailLog.Status.PENDING) | Q(status=EmailLog.Status.FAILED, error="space_suspended")
    count = EmailLog.objects.filter(waiting, makerspace_id=space.pk, email_retryable=True).update(
        status=EmailLog.Status.SKIPPED, error=ARCHIVED_REASON, email_retry_at=None,
        lease_token=new_token(), updated_at=timezone.now())
    if count:
        audit.record(actor, "space_control.held_mail_cancelled", makerspace=space, target=space,
                     meta={"count": count, "reason_code": ARCHIVED_REASON})
    return count
