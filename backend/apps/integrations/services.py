from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.integrations.delivery_sources import has_retry_content, retry
from apps.integrations.dispatch import enqueue_email
from apps.integrations.models import EmailLog
from apps.integrations.smtp_validation import sending_claim_is_stale


class EmailRetryError(Exception):
    pass


def audit_uncertain_claim(log, *, actor=None):
    audit.record(
        actor, "email.delivery_uncertain", makerspace=log.makerspace, target=log,
        meta={"previous_status": log.status, "attempt": log.attempts + 1,
              "previous_claim_at": log.updated_at.isoformat()},
    )


def retry_email_log(actor, log):
    # A SENDING row is normally an in-flight claim
    # (must NOT be retried — that would double-deliver), but a STALE claim means the
    # worker died after claiming and before committing the result, leaving it stuck
    # forever — surface that in the Retry path so it stays recoverable without a DB fix.
    from apps.encryption.write_fence import assert_mapped_write_allowed

    held = (log.source_kind == "events.ticket_claim" and isinstance(log.source_metadata, dict)
            and (log.source_metadata.get("quota_admission") == "held" or
                 log.source_metadata.get("quota_admission") == "reserved" and
                 log.status == EmailLog.Status.FAILED))
    from .dispatch_outbox import admit_held_email
    if not admit_held_email(log, manual=True):
        raise EmailRetryError(gettext("Email quota or source admission refused."))
    with transaction.atomic():
        from apps.tenant_migration.gate_runtime import assert_write_allowed, has_held_tenant_boundary
        if log.makerspace_id and not has_held_tenant_boundary(log.makerspace_id):
            assert_write_allowed(log.makerspace_id)
        assert_mapped_write_allowed(log.makerspace_id)
        from .reminder_routing import lock_notification_makerspaces
        if log.makerspace_id is not None:
            from .broadcasts_delivery import lock_broadcast_delivery
            lock_broadcast_delivery(log)
        lock_notification_makerspaces((log.makerspace_id,), role="write")
        locked = EmailLog.objects.select_for_update().get(pk=log.pk)
        from .dispatch_admit import quota_refusal_is_terminal
        if quota_refusal_is_terminal(locked):
            raise EmailRetryError(gettext("Email quota or source admission refused."))
        from .mail_providers.outbox import claim_due
        from .mail_retry_policy import unresolved_acceptance, rearm_rejected_configuration
        if unresolved_acceptance(locked) or (not claim_due(locked) and not rearm_rejected_configuration(locked)):
            raise EmailRetryError(gettext("Delivery is deferred or requires acceptance reconciliation."))
        if locked.status == EmailLog.Status.SENDING and not sending_claim_is_stale(locked):
            raise EmailRetryError(gettext("This email is still sending; only stalled sends can be retried."))
        from .stale_pending import is_stale
        if (locked.status not in (EmailLog.Status.FAILED, EmailLog.Status.SENDING)
                and not (held and locked.status == EmailLog.Status.PENDING) and not is_stale(locked)):
            raise EmailRetryError(gettext("Only failed or stalled emails can be retried."))
        if not has_retry_content(locked):
            raise EmailRetryError(gettext("This email cannot be retried (no stored content)."))
        previous_status, attempts = locked.status, locked.attempts
        if previous_status == EmailLog.Status.SENDING:
            audit_uncertain_claim(locked, actor=actor)
        try:
            retry(locked, actor)
        except ValidationError as exc:
            detail = exc.detail.get("detail", exc.detail) if isinstance(exc.detail, dict) else exc.detail
            raise EmailRetryError(" ".join(map(str, detail)) if isinstance(detail, list) else str(detail)) from exc
        locked.status = EmailLog.Status.PENDING
        locked.error = ""
        from .delivery_lease import new_token
        locked.lease_token = new_token()  # fences out a stalled SENDING holder
        locked.save(update_fields=["status", "error", "lease_token", "updated_at"])
        audit.record(
            actor,
            "email.retried",
            makerspace=locked.makerspace,
            target=locked,
            meta={"email_log_id": locked.pk, "event": locked.event, "stream": locked.stream,
                  "previous_status": previous_status, "attempts": attempts},
        )
        transaction.on_commit(lambda: enqueue_email(locked.pk), robust=True)
        return locked


def readmit_platform_slot(log, *, manual=False, platform_path=None):
    """Reserve today's transport path without recounting daily or tenant admission."""
    if log.source_kind != "events.ticket_claim" or not isinstance(log.source_metadata, dict):
        return True
    from django.db.models import Q
    from apps.makerspaces.servability import is_servable
    from apps.managed_hosting import platform_limits
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    from apps.encryption.write_fence import assert_mapped_write_allowed
    from .mail_retry_policy import unresolved_acceptance, rearm_rejected_configuration
    from .delivery_lease import refresh_keeping_lease
    assert_write_allowed(log.makerspace_id)
    with transaction.atomic():
        from apps.core.lock_order import enter_pii_fence

        enter_pii_fence((log.makerspace_id,))
        assert_mapped_write_allowed(log.makerspace_id)
        space = lock_makerspace(log.makerspace_id, role="write", no_key=True)
        current = EmailLog.objects.select_for_update().get(pk=log.pk)
        if platform_path is None:
            platform_path = space.email_provider == "inherit" or not platform_limits.uses_own_email(space)
        # A retained quota slot is not continuing permission to use its sender.
        from apps.managed_hosting.platform_switch import platform_allowed
        if platform_path and not platform_allowed(space, "email"):
            return False
        failed = current.status == EmailLog.Status.FAILED
        needs_slot = platform_path and (current.provider_source != "platform" or failed)
        released_slot = current.provider_source == "platform" and failed
        if (current.source_metadata.get("quota_admission") != "reserved" or
                current.status in (EmailLog.Status.SENT, EmailLog.Status.SKIPPED) or
                not (needs_slot or released_slot)):
            refresh_keeping_lease(log)
            return True
        if not is_servable(space) or unresolved_acceptance(current):
            return False
        from .mail_providers.outbox import claim_due
        due = claim_due(current)
        if not due and not manual:
            return False
        from .dispatch_outbox import email_skip_reason
        if email_skip_reason(space, current.to_email, user_id=current.recipient_id,
                             feature=current.feature, stream=current.stream, event=current.event):
            return False
        month = platform_limits._month_start()
        period = month.date().isoformat()
        older = EmailLog.objects.filter(makerspace=space, source_kind="events.ticket_claim",
            provider_source="platform", created_at__lt=month).filter(
                Q(source_metadata__quota_month=period) | Q(source_metadata__platform_quota_month=period)
            ).exclude(status__in=(EmailLog.Status.FAILED, EmailLog.Status.SKIPPED)).count()
        if platform_path and platform_limits.platform_refusal(space, "platform_email_monthly", adding=1 + older):
            return False
        if not due and not rearm_rejected_configuration(current):
            return False
        if platform_path:
            current.source_metadata = {**current.source_metadata, "platform_quota_month": period}
        current.provider_source = "platform" if platform_path else ""
        # A queued path change reserves a slot without resetting an active claim.
        if current.status == EmailLog.Status.FAILED:
            current.status, current.error = EmailLog.Status.PENDING, ""
        current.save(update_fields=["source_metadata", "provider_source", "status", "error", "updated_at"])
        refresh_keeping_lease(log)
        return True
