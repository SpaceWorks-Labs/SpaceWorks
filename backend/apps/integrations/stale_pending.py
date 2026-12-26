"""Mail and chat rows whose worker stopped between the commit and the send.

A row still PENDING some minutes after its commit never reached a provider: every sender marks it SENDING
first. So it goes out late through the ordinary claim, where the row lock lets one worker win. A row past its
age limit, or one whose text was never stored (codes, links), is closed with a reason instead.

Left alone: ``deferred:`` rows (their reminder sends them), backed-off mail, personal envelopes and
broadcasts (each has its own recovery), and the free profile (its tick drains pending rows itself).
"""
import logging
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_audited_rows

from .broadcasts_registry import ADAPTERS
from .delivery_lease import new_token
from .delivery_sources import finished, has_retry_content
from .models import EmailLog, NotificationDeliveryLog

logger = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=20)  # longer than a sealed code lives and than one send may take
NOT_SENT_IN_TIME = "delivery_not_sent_in_time"
MAIL_LIMIT = timedelta(hours=24)
SHORT_LIMIT = timedelta(hours=6)  # room messages and reminders speak about now
INVITE_LIMIT = timedelta(days=7)  # the card, ticket or invitation is checked again before it goes
INVITES = frozenset({"id_programmes.invite", "events.ticket_claim", "event_invitation"})
OWN_RECOVERY = "notification.envelope"
SCAN_FACTOR = 20  # rows examined per row handled: a paused space's refused rows do not hold up the rest


def is_stale(log, now=None):
    now = now or timezone.now()
    retry_at = getattr(log, "email_retry_at", None)
    return bool(log.status == "pending" and log.updated_at <= now - STALE_AFTER
                and not log.error.startswith("deferred:") and (retry_at is None or retry_at <= now))


def too_late(log, now=None):
    """Too old for its kind, or nothing is stored to send: the code or link in it is not sent late."""
    if isinstance(log, EmailLog):
        if not has_retry_content(log):
            return True
        limit = (INVITE_LIMIT if log.source_kind in INVITES
                 else SHORT_LIMIT if "reminder" in log.event else MAIL_LIMIT)
    else:
        limit = SHORT_LIMIT
    return log.created_at < (now or timezone.now()) - limit


def _rows(model, now):
    rows = model.objects.filter(status="pending", updated_at__lte=now - STALE_AFTER).exclude(
        error__startswith="deferred:")
    if model is EmailLog:
        rows = rows.filter(Q(email_retry_at=None) | Q(email_retry_at__lte=now)).exclude(
            source_kind__in=[OWN_RECOVERY, *ADAPTERS])
    return rows.order_by("updated_at", "pk")


@transaction.atomic
def _locked(log):
    """The row again under its locks, or None when somebody else took it meanwhile."""
    row = lock_audited_rows(type(log).objects.filter(pk=log.pk), role="write").first()
    return row if row is not None and is_stale(row) else None


def close(log):
    with transaction.atomic():
        row = _locked(log)
        if row is None:
            return False
        row.status, row.error, row.lease_token = "failed", NOT_SENT_IN_TIME, new_token()
        row.save(update_fields=["status", "error", "lease_token", "updated_at"])
    if isinstance(row, EmailLog):
        finished(row)
    return True


def send_again(log):
    """Hand the row to the ordinary task. The new token shuts out an inline sender that wakes up late."""
    if isinstance(log, EmailLog):
        from .services import retry_email_log
        retry_email_log(None, log)
        return True
    from .dispatch_channels import _enqueue_notification
    with transaction.atomic():
        row = _locked(log)
        if row is None:
            return False
        row.lease_token = new_token()
        row.save(update_fields=["lease_token", "updated_at"])
        transaction.on_commit(lambda: _enqueue_notification(row.pk), robust=True)
    return True


def recover(limit=100):
    """Send or close up to ``limit`` waiting rows of each kind. -> {"sent", "closed", "refused"}"""
    from apps.operations.cloud_jobs import bounded
    from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

    from .mail_providers.budget_config import free_profile
    from .notification_cutover import sending_allowed

    counts = {"sent": 0, "closed": 0, "refused": 0}
    if free_profile() or not sending_allowed():
        return counts
    now, reasons = timezone.now(), Counter()
    for model in (EmailLog, NotificationDeliveryLog):
        handled = 0
        ids = list(_rows(model, now).values_list("pk", flat=True)[:limit * SCAN_FACTOR])
        for pk in bounded.items(ids):
            if handled >= limit:
                break
            log = model.objects.filter(pk=pk).first()
            if log is None or not is_stale(log):
                continue
            late = too_late(log, now)
            try:
                done = close(log) if late else send_again(log)
            except (BudgetExpired, GuardLost):
                raise
            except Exception as exc:  # a paused space or a refusing source: the next run asks again
                counts["refused"] += 1
                reasons[type(exc).__name__] += 1
                continue
            if done:
                handled += 1
                counts["closed" if late else "sent"] += 1
    if reasons:
        logger.warning("stale_delivery_refused", extra={"failure_types": dict(reasons)})
    return counts
