"""A mail error nobody expected is said aloud and never leaves its row claimed.

Refusals a sender knows about are handled where they happen. Anything else used to pass through the
worker with the row still SENDING, which no sweep picks up, or end in one log line without a cause.
The traceback goes to the log (the formatters print class names and frames, never messages).
"""
import logging
from functools import wraps

from django.db import transaction

from .constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS
from .delivery_lease import LeaseLost, lease_save
from .mail_retry_policy import HANDED_OVER, UNEXPECTED
from .models import EmailLog
from .smtp_validation import sanitize_email_error

logger = logging.getLogger(__name__)


def _tell(log, *, operator=True):
    """The source's own record of the outcome and, once the row is not tried again, the operator."""
    from .delivery_sources import finished
    from .operation_failure_hooks import email as observe_email

    if operator:
        observe_email(log)
    finished(log)


def _fail(row, exc):
    """Failed, with the ordinary backoff; after the last attempt nothing takes the row again by itself."""
    from .mail_providers.budget_config import free_profile
    from .mail_providers.outbox import failed_delivery

    row.status, row.error = EmailLog.Status.FAILED, UNEXPECTED + type(exc).__name__
    fields = ["status", "error", "attempts", "updated_at", "email_retryable", "email_retry_at"]
    if free_profile():  # the drain takes a retryable row at once unless it is told when
        failed_delivery(row, exc)
    row.attempts += 1
    # The ordinary failure path may already have made it permanent before the last attempt.
    ended = not row.email_retryable or row.attempts >= ENVELOPE_DELIVERY_MAX_ATTEMPTS
    if ended:
        row.email_retryable, row.email_retry_at = False, None
    lease_save(row, fields)
    return ended


def _close_claim(log):
    """The row this worker still holds as SENDING, if any.

    A row still PENDING stays: the sweep sends it again.
    """
    if not log.lease_token:
        return None
    return EmailLog.objects.filter(pk=log.pk, lease_token=log.lease_token, status=EmailLog.Status.SENDING).first()


def _hold(row):
    """It reached a provider, so the outcome is unknown: failed for good, and nothing sends it again.

    Never left SENDING: that counts as in flight for ever and holds up the send reconciliation.
    """
    from .delivery_sources import asks_before_repeat

    row.status, row.error = EmailLog.Status.FAILED, HANDED_OVER
    row.attempts += 1
    row.email_retryable, row.email_retry_at = False, None
    fields = ["status", "error", "attempts", "updated_at", "email_retryable", "email_retry_at"]
    if asks_before_repeat(row):
        row.source_metadata = {**row.source_metadata, "acceptance": "unknown"}
        fields.append("source_metadata")
    lease_save(row, fields)
    return True


def reported(deliver):
    """Wrap the one function every email goes through."""
    @wraps(deliver)
    def wrapper(log, *args, **kwargs):
        from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

        log.handed_to_transport = False
        try:
            return deliver(log, *args, **kwargs)
        except (LeaseLost, BudgetExpired, GuardLost):
            raise
        except Exception as exc:
            logger.error("email_delivery_unexpected", exc_info=True,
                         extra={"email_log_id": log.pk, "error_class": type(exc).__name__})
            try:
                row = _close_claim(log)
                if not row:
                    raise exc
                ended = _hold(row) if log.handed_to_transport else _fail(row, exc)
            except Exception as again:
                if again is not exc:
                    logger.error("email_delivery_unexpected_not_recorded", exc_info=True,
                                 extra={"email_log_id": log.pk, "error_class": type(again).__name__})
                raise exc
            try:
                _tell(row, operator=ended)
            except Exception as again:  # the row already says failed; the notice is best effort
                logger.error("email_delivery_unexpected_not_told", exc_info=True,
                             extra={"email_log_id": log.pk, "error_class": type(again).__name__})
            return row
    return wrapper


def enqueue_failed(log_id, exc, log_to):
    """The task could not be queued, or ran eagerly and raised: fail the untouched row and say why."""
    from apps.encryption.write_fence import assert_mapped_write_allowed

    log_to.error("email_enqueue_failed", exc_info=exc,
                 extra={"email_log_id": log_id, "error_class": type(exc).__name__})
    failed = None
    with transaction.atomic():
        candidate = EmailLog.objects.only("makerspace_id").filter(pk=log_id).first()
        if candidate is not None:
            assert_mapped_write_allowed(candidate.makerspace_id)
            log = EmailLog.objects.select_for_update().filter(pk=log_id).first()
            if log and log.status == EmailLog.Status.PENDING and not (log.error or log.lease_token):
                log.status = EmailLog.Status.FAILED
                log.error = sanitize_email_error(exc)
                log.save(update_fields=["status", "error", "updated_at"])
                failed = log
    if failed is not None:
        _tell(failed)
