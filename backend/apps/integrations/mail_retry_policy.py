"""A retry cannot erase uncertain provider acceptance or a deferred allowance."""
from django.utils import timezone


def unresolved_acceptance(log):
    if log.source_kind == "notification.envelope" and log.source_metadata.get("canonical_acceptance") in {"sending", "unknown"}:
        return True
    from .mail_providers.budget_config import free_profile
    if not free_profile():
        return False
    from apps.operations.models import CloudEmailReservation
    return CloudEmailReservation.objects.filter(log_id=log.pk, state__in=["reserved", "uncertain"]).exists()


NOT_CONFIRMED = "email_not_confirmed"


def only_a_person_may_repeat(log):
    """The mail may have arrived and its source asks first: no worker, sweep or cron sends it again.

    A person's retry sets the row back to pending, so this no longer holds for that one attempt."""
    from .delivery_sources import asks_before_repeat
    return asks_before_repeat(log) and (
        log.status == "sending" or log.status == "failed" and log.source_metadata.get("acceptance") == "unknown")


def note_acceptance(log, refused):
    """Record whether this failed attempt may have arrived. Once one may have, a later refusal does not undo it."""
    unknown = not refused or log.source_metadata.get("acceptance") == "unknown"
    log.source_metadata = {**log.source_metadata, "acceptance": "unknown" if unknown else "definite_nonacceptance"}
    if unknown:
        log.error = NOT_CONFIRMED


def rearm_rejected_configuration(log):
    """Operator retry needs definite nonacceptance and a newer accepted test.

    Existing receipts are never released/relabelled here. Source retry authority is
    still checked by retry_email_log in the same transaction.
    """
    from .mail_providers.budget_config import free_profile
    if not free_profile() or log.email_retryable or unresolved_acceptance(log):
        return False
    if log.email_retry_at and log.email_retry_at > timezone.now():
        return False
    from apps.operations.models import CloudEmailReservation
    receipts = CloudEmailReservation.objects.filter(log_id=log.pk)
    if not receipts.exists() or receipts.exclude(state="released").exists():
        return False
    from apps.audit.models import AuditLog
    if not AuditLog.objects.filter(action="email.transport_tested", makerspace_id=log.makerspace_id,
                                  meta__accepted=True, created_at__gt=log.updated_at).exists():
        return False
    log.email_retryable, log.email_retry_at = True, None
    log.save(update_fields=["email_retryable", "email_retry_at"])
    return True
