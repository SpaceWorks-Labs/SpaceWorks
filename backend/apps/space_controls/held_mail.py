"""Mail held while a space was paused is sent once the pause ends (#185(1), #195).

A paused space's delivery task refuses before it claims the row (the source gate), so
the EmailLog stays PENDING: held, not dropped. The free profile's drain picks such rows
up on its own; the full profile enqueued each row exactly once, so nothing would retry
it. Unpausing therefore re-enqueues the space's held rows after the commit. Quiet-hours
and digest deferrals (``error`` = ``deferred:...``) keep their own release reminder.

Archiving is different: nobody expects old mail when a space returns months later. Whatever
still waits then, deferrals and mail queued for an automatic retry included, is cancelled with the
reason ``space_archived`` in the same transaction (decision 2209), and unarchiving cancels anything
stranded in between. Finished failures and mail a provider may already have accepted are left as
they are. A row a worker was still sending when the space was archived could not record its result,
so unarchiving closes it as failed with an unknown result: never sent again, never called sent.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Case, F, Func, JSONField, Q, When
from django.db.models.functions import JSONObject
from django.db.models.lookups import GreaterThan
from django.utils import timezone

from apps.audit import services as audit

logger = logging.getLogger(__name__)

ARCHIVED_REASON = "space_archived"
UNKNOWN_RESULT = "email_result_unknown"
# The full profile retries a failure from its own task: the longest wait is 15.5 minutes plus the send itself.
TASK_RETRY_WINDOW = timedelta(minutes=20)
TASK_ATTEMPTS = 4  # `deliver_email_task`: the first try and three retries; a manual retry adds four more
PREVIOUS_ERROR = "error_before_archive"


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


def _retry_waits(now):
    """Failed rows an automatic retry would still take; every other failure is finished history."""
    from apps.integrations.mail_providers.budget_config import free_profile
    from apps.integrations.models import EmailLog
    live = Q(error="space_suspended")  # a ticket invite refused by the pause, waiting for its end
    if free_profile():
        live |= Q(email_retryable=True)
    else:
        tries_left = Q(attempts=0) | Q(GreaterThan(F("attempts") % TASK_ATTEMPTS, 0))
        live |= Q(email_retry_at__isnull=False) | Q(updated_at__gte=now - TASK_RETRY_WINDOW) & tries_left
    return Q(status=EmailLog.Status.FAILED) & live


def _settled(space):
    """Rows no retry takes: spent envelope budgets, final quota refusals, possibly accepted mail."""
    from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS
    from apps.integrations.dispatch_admit import terminal_quota_refusals
    from apps.integrations.models import EmailLog
    from apps.operations.models import CloudEmailReservation
    rows = EmailLog.objects.filter(makerspace_id=space.pk).order_by()
    finished = Q(status=EmailLog.Status.FAILED) & (
        Q(source_kind="notification.envelope", attempts__gte=ENVELOPE_DELIVERY_MAX_ATTEMPTS)
        | terminal_quota_refusals())
    accepted = Q(source_metadata__canonical_acceptance__in=["sending", "unknown"]) | Q(
        pk__in=CloudEmailReservation.objects.filter(
            state__in=["reserved", "uncertain"], log__isnull=False).values("log_id"))
    return rows.filter(finished | accepted).values("pk")


def cancel_held_mail(space, actor):
    """Retire the space's unsent mail; the caller holds the space lock. Returns the count."""
    from apps.integrations.delivery_lease import new_token
    from apps.integrations.models import EmailLog
    now = timezone.now()
    # A non-retryable pending row may already have been accepted, so it stays for reconciliation.
    waiting = Q(status=EmailLog.Status.PENDING) | _retry_waits(now)
    count = EmailLog.objects.filter(waiting, makerspace_id=space.pk, email_retryable=True).exclude(
        pk__in=_settled(space)).update(
        # The failure it had stays readable: "cancelled" alone would claim that nothing was ever tried.
        source_metadata=Case(When(status=EmailLog.Status.FAILED, then=Func(
            F("source_metadata"), JSONObject(**{PREVIOUS_ERROR: F("error")}), template="(%(expressions)s)",
            arg_joiner=" || ", output_field=JSONField())), default=F("source_metadata")),
        status=EmailLog.Status.SKIPPED, error=ARCHIVED_REASON, email_retry_at=None,
        lease_token=new_token(), updated_at=now)
    if count:
        audit.record(actor, "space_control.held_mail_cancelled", makerspace=space, target=space,
                     meta={"count": count, "reason_code": ARCHIVED_REASON})
    return count


def close_unknown_mail(space, actor):
    """On unarchive: close mail whose sender could not record a result. Returns the count."""
    from apps.integrations.delivery_lease import new_token
    from apps.integrations.models import EmailLog
    from apps.integrations.smtp_validation import SENDING_CLAIM_STALE_BUFFER_SECONDS, email_task_hard_limit
    now = timezone.now()
    stale = now - timedelta(seconds=email_task_hard_limit() + SENDING_CLAIM_STALE_BUFFER_SECONDS)
    count = EmailLog.objects.filter(
        makerspace_id=space.pk, status=EmailLog.Status.SENDING, updated_at__lte=stale).update(
        status=EmailLog.Status.FAILED, error=UNKNOWN_RESULT, email_retryable=False, email_retry_at=None,
        lease_token=new_token(), updated_at=now)
    if count:
        audit.record(actor, "space_control.unknown_mail_closed", makerspace=space, target=space,
                     meta={"count": count, "reason_code": UNKNOWN_RESULT})
    return count
