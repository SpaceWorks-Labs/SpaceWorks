"""Mail and chat rows whose worker stopped between the commit and the send.

A row still PENDING some minutes after its commit never reached a provider: every sender marks it SENDING
first. So it goes out late through the ordinary claim, where the row lock lets one worker win. A row past its
age limit, or one whose text was never stored (codes, links), is closed with a reason instead.

Left alone: ``deferred:`` rows (their reminder sends them), backed-off mail, personal envelopes and
broadcasts (each has its own recovery), and the free profile (its tick drains pending rows itself).
"""
import logging
from collections import Counter
from datetime import datetime, timedelta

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
SHORT_LIMIT = timedelta(hours=6)  # the default: nothing checks a stored notice again, so it may be superseded
LASTING_LIMIT = timedelta(days=7)
# The only mail that may go that late, by source kind or event, each with why it cannot mislead then (2404).
# A kind that is not listed is short and ends in the staff summary.
LASTING = {
    "document_issued": "invoice or receipt; its source checks the document and the payer again",
    "payments.document": "invoice or receipt; checked again",
    "payment_received": "receipt: the payment happened",
    "refund_issued": "refund decision: the money was returned",
    "refund_request_approved": "refund decision already taken",
    "refund_request_declined": "refund decision already taken",
    "hosting_invoice_issued": "invoice; checked to be still open",
    "hosting_invoice_overdue": "invoice; checked to be still open",
    "hosting_invoice_paid": "receipt; the invoice is checked again",
    "hosting_invoice_payment_failed": "the bill is still unpaid; the invoice is checked to be still open",
    "hosting_invoice_voided": "invoice notice; checked to be still void",
    "accounts.authority_change": "security notice; checked against the account",
    "payments.account_changed": "security notice; says what changed at a named time, checked against its record",
    "accounts.security_notice": "security notice without a link or code; checked against the account",
    "accounts.platform_authority": "security notice; the authority is checked to be still held",
    "organization.authority_operational": "security notice; the authority is checked again",
    "id_programmes.invite": "the card and invitation are checked again",
    "events.ticket_claim": "the place is checked to be still held",
    "payment_money_unbooked": "the reported money stays unbooked until somebody records it by hand",
    "event_invitation": "the invitation and its sender are checked again",
}
# A confirmed booking: late only while it is ahead, and its source checks that it still stands.
BOOKED = frozenset({"bookings.guest_mailbox"})
OWN_RECOVERY = "notification.envelope"
SECURITY_WAIT = timedelta(hours=24)
SECURITY_NOTICE = "accounts.security_notice"
SECURITY = "accounts.security_alert"  # its own recovery mints a new link; the sweep only closes what that left behind
SCAN_FACTOR = 20  # rows examined per row handled: a paused space's refused rows do not hold up the rest


def is_stale(log, now=None):
    now = now or timezone.now()
    retry_at = getattr(log, "email_retry_at", None)
    return bool(log.status == "pending" and log.updated_at <= now - STALE_AFTER
                and not log.error.startswith("deferred:") and (retry_at is None or retry_at <= now))


def too_late(log, now=None):
    """Too old for its kind, or nothing is stored to send: the code or link in it is not sent late."""
    if isinstance(log, EmailLog):
        # A security notice with no stored address (encryption on) cannot be written again: close it as failed.
        if not has_retry_content(log) or (log.source_kind == SECURITY_NOTICE and not log.to_email):
            return True
        limit = LASTING_LIMIT if _stays_true(log, now) else SHORT_LIMIT
    else:
        limit = SHORT_LIMIT
    return log.created_at < (now or timezone.now()) - limit


def _stays_true(log, now=None):
    if "reminder" in log.event:  # speaks about now, whatever sent it
        return False
    if log.source_kind in LASTING or log.event in LASTING:
        return True
    if log.source_kind not in BOOKED:
        return False
    try:
        return datetime.fromisoformat(log.source_metadata["starts_at"]) > (now or timezone.now())
    except (KeyError, TypeError, ValueError):
        return False


def _rows(model, now):
    rows = model.objects.filter(status="pending", updated_at__lte=now - STALE_AFTER).exclude(
        error__startswith="deferred:")
    if model is EmailLog:
        rows = rows.filter(Q(email_retry_at=None) | Q(email_retry_at__lte=now)).exclude(
            source_kind__in=[OWN_RECOVERY, *ADAPTERS]).exclude(
            source_kind=SECURITY, created_at__gte=now - SECURITY_WAIT)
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


def _tell(closed):
    """One staff alert per space and pass. Rows from before the update that brought this outbox raise none.

    Only never-tried rows: a tried one had its own alert, and the summary is checked against its first row."""
    from apps.operations.notifications_p2_alerts import notify_not_sent

    from .notification_cutover import state

    since, spaces = state().activated_at, {}
    for log in closed:
        if (log.makerspace_id and log.event != "email.failed" and not log.attempts
                and since and log.created_at >= since):
            spaces.setdefault(log.makerspace_id, []).append(log)
    for logs in spaces.values():
        notify_not_sent(logs[0], len(logs))


def recover(limit=100):
    """Send or close up to ``limit`` waiting rows of each kind. -> {"sent", "closed", "refused"}"""
    from apps.operations.cloud_jobs import bounded
    from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

    from .mail_providers.budget_config import free_profile
    from .notification_cutover import sending_allowed

    counts = {"sent": 0, "closed": 0, "refused": 0}
    if free_profile() or not sending_allowed():
        return counts
    now, reasons, closed = timezone.now(), Counter(), []
    try:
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
                    if late and model is EmailLog:
                        closed.append(log)
    finally:  # a stopped pass still tells about the rows it closed
        _tell(closed)
    if reasons:
        logger.warning("stale_delivery_refused", extra={"failure_types": dict(reasons)})
    return counts
