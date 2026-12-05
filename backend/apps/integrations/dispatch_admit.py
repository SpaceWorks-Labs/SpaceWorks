"""Admission of an unadmitted recoverable email source (split out of dispatch_outbox.py for the 300-line ceiling).

`dispatch_outbox` re-exports `admit_held_email`; it imports the reservation helpers back lazily to avoid a cycle.
"""
from django.db import transaction

from apps.integrations.models import EmailLog


def admit_held_email(log, *, manual=False):
    """Every unadmitted recoverable source reserves once before any claim."""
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
        space = Makerspace.objects.select_for_update(no_key=True).get(pk=log.makerspace_id)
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
