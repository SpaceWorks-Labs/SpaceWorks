"""Atomic user-requested retries; transport remains at-least-once after provider acceptance."""

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.integrations.delivery_sources import has_retry_content, retry
from apps.integrations.models import EmailLog, NotificationDeliveryLog
from apps.tenant_migration.gate_runtime import tenant_write


def retry_delivery(actor, log, *, expected_generation=None):
    from apps.integrations.dispatch import _enqueue
    from apps.integrations.dispatch_channels import _enqueue_notification
    if not (actor and actor.is_authenticated and actor.is_active and actor.access_status == "active") or not rbac.can(
        actor, rbac.Action.MANAGE_MAKERSPACE, log.makerspace_id,
    ):
        raise PermissionDenied()
    if log.makerspace_id is None:
        raise ValidationError({"makerspace": gettext("Use the platform email controls for platform mail.")})
    enqueue = _enqueue if isinstance(log, EmailLog) else _enqueue_notification
    with tenant_write(log.makerspace_id):
        from .reminder_routing import lock_notification_makerspaces
        if isinstance(log, EmailLog):
            from apps.encryption.write_fence import assert_mapped_write_allowed
            from .broadcasts_delivery import lock_broadcast_delivery
            assert_mapped_write_allowed(log.makerspace_id)
            lock_broadcast_delivery(log)
        lock_notification_makerspaces((log.makerspace_id,), role="write")
        locked = rbac.scope_by_action(
            actor, rbac.Action.MANAGE_MAKERSPACE, type(log).objects.all(),
        ).select_for_update().filter(pk=log.pk, makerspace_id=log.makerspace_id).first()
        if locked is None:
            raise NotFound(gettext("This delivery was removed by retention."))
        if expected_generation is not None and expected_generation != locked.retry_generation:
            return locked
        from .smtp_validation import sending_claim_is_stale
        from .stale_pending import is_stale
        # Its worker stopped before the send (pending) or during it (sending): only then may a person repeat it.
        stopped = is_stale(locked) or locked.status == "sending" and sending_claim_is_stale(locked)
        if locked.status in ("pending", "sending", "sent") and not stopped:
            return locked
        if locked.status != "failed" and not stopped:
            raise ValidationError({"status": gettext("Only failed deliveries may be retried.")})
        from apps.integrations.dispatch import email_module_blocks
        from apps.integrations.dispatch_channels import channel_module_blocks, configuration_blocks

        blocked = email_module_blocks(locked.makerspace, locked.stream, locked.event) if isinstance(
            locked, EmailLog,
        ) else channel_module_blocks(locked.makerspace, locked.channel)
        if blocked:
            raise ValidationError({"module": gettext("This delivery channel is disabled.")})
        if isinstance(log, EmailLog) and not has_retry_content(locked):
            raise ValidationError({"detail": gettext("This email has no stored content to retry.")})
        if isinstance(log, EmailLog):
            from .mail_providers.outbox import claim_due
            from .mail_retry_policy import unresolved_acceptance, rearm_rejected_configuration
            if unresolved_acceptance(locked) or (not claim_due(locked) and not rearm_rejected_configuration(locked)):
                raise ValidationError({"detail": gettext("Delivery is deferred or requires acceptance reconciliation.")})
            retry(locked, actor)
        fields = ["status", "error", "retry_generation", "updated_at"]
        if stopped:
            from .delivery_lease import new_token
            locked.lease_token = new_token()  # shuts out the first worker if it wakes up late
            fields.append("lease_token")
        if isinstance(locked, NotificationDeliveryLog):
            from apps.makerspaces import limits
            if configuration_blocks(locked.makerspace, locked.channel):
                raise ValidationError({"code": "notification_channel_configuration_disabled",
                                       "detail": gettext("Room sending is disabled for this channel.")})
            if locked.quota_reserved_at is None:
                if not limits.reserve_notification_quota(locked.makerspace, locked.channel):
                    raise ValidationError({"code": "notification_quota_exceeded",
                                           "detail": gettext("The notification quota for this channel is exhausted.")})
                locked.quota_reserved_at = timezone.now()
                fields.append("quota_reserved_at")
        locked.status = "pending"
        locked.error = ""
        locked.retry_generation += 1
        locked.save(update_fields=fields)
        if isinstance(log, EmailLog):
            audit.record(actor, "email.retried", makerspace=locked.makerspace, target=locked,
                         meta={"email_log_id": locked.pk, "event": locked.event, "stream": locked.stream})
        else:
            audit.record(actor, "notification.delivery_requeued", makerspace=locked.makerspace, target=locked,
                         meta={"channel": locked.channel, "event": locked.event, "attempts": locked.attempts})
        transaction.on_commit(lambda: enqueue(locked.pk), robust=True)
        return locked
