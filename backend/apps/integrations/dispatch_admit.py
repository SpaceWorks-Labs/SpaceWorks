"""Admission of an unadmitted recoverable email source (split out of dispatch_outbox.py for the 300-line ceiling).

`dispatch_outbox` re-exports `admit_held_email`; it imports the reservation helpers back lazily to avoid a cycle.
"""
from django.db import transaction
from django.db.models import Q

from apps.core.lock_order import enter_pii_fence, lock_makerspaces
from apps.integrations.models import EmailLog

MONTHLY_QUOTA_PREFIX = "This space has used the emails this month included in its plan ("
PLATFORM_QUOTA_PREFIX = "This space has used the emails sent with the platform mail account this month allowed by the platform ("


def terminal_quota_refusals():
    from .dispatch_outbox import DAILY_QUOTA_REASON

    return (
        Q(source_metadata__has_key="quota_refusal")
        | (Q(status=EmailLog.Status.FAILED)
           & (Q(error=DAILY_QUOTA_REASON) | Q(error__startswith=MONTHLY_QUOTA_PREFIX)
              | Q(error__startswith=PLATFORM_QUOTA_PREFIX))
           & ~Q(source_kind="events.ticket_claim", source_metadata__contains={"quota_admission": "held"}))
    )


def quota_refusal_is_terminal(log):
    """Keep both current and legacy cap refusals out of the sending paths."""
    from .dispatch_outbox import DAILY_QUOTA_REASON
    if isinstance(log.source_metadata, dict) and log.source_metadata.get("quota_refusal"):
        return True
    if log.status != EmailLog.Status.FAILED:
        return False
    if (log.source_kind == "events.ticket_claim" and isinstance(log.source_metadata, dict)
            and log.source_metadata.get("quota_admission") == "held"):
        return False  # This source reserves quota again before every attempt.
    return log.error == DAILY_QUOTA_REASON or log.error.startswith((MONTHLY_QUOTA_PREFIX, PLATFORM_QUOTA_PREFIX))


def admit_held_email(log, *, manual=False):
    """Every unadmitted recoverable source reserves once before any claim."""
    if quota_refusal_is_terminal(log):
        return False
    if log.source_kind != "events.ticket_claim" or not isinstance(log.source_metadata, dict):
        return True
    if log.source_metadata.get("quota_admission") != "held":
        from .services import readmit_platform_slot
        return readmit_platform_slot(log, manual=manual)
    from .delivery_lease import refresh_keeping_lease
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import is_servable
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    from .dispatch_outbox import _reserve_email, email_skip_reason
    assert_write_allowed(log.makerspace_id)
    with transaction.atomic():
        enter_pii_fence((log.makerspace_id,))
        lock_makerspaces((log.makerspace_id,), role="write", serialize=True, for_pii=True)
        space = Makerspace.objects.get(pk=log.makerspace_id)
        current = EmailLog.objects.select_for_update().get(pk=log.pk)
        if not isinstance(current.source_metadata, dict) or current.source_metadata.get("quota_admission") != "held":
            refresh_keeping_lease(log)
            from .services import readmit_platform_slot
            return readmit_platform_slot(log, manual=manual)
        if not is_servable(space):
            return False
        fields = ("to_email", "subject", "text_body", "html_body", "stream", "event", "audience",
                  "connection_kind", "recipient_id", "feature", "source_kind", "source_id", "source_metadata")
        values = {name: getattr(current, name) for name in fields}
        reason = email_skip_reason(space, current.to_email, user_id=current.recipient_id,
                                  feature=current.feature, stream=current.stream, event=current.event)
        if reason:
            return False
        admitted = _reserve_email({**values, "makerspace": space, "held_intent": current})
        refresh_keeping_lease(log)
        return admitted.status == EmailLog.Status.PENDING
