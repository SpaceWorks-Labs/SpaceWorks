"""Short delivery claim transaction; no provider I/O under a row lock."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models_contract import NotificationDelivery as Delivery
from .notification_cutover import guarded


@guarded(sending=True)
def claim(delivery_id):
    from django.conf import settings
    from .notification_delivery import MAX_ATTEMPTS, SUCCESS
    now = timezone.now()
    with transaction.atomic():
        row = Delivery.objects.select_for_update().get(pk=delivery_id)
        if not row.historical and row.channel == "email" and (row.claim_until is None or row.claim_until <= now):
            from .models_email import EmailLog
            from .notification_resolution import policy_rows
            log = policy_rows(EmailLog, row.makerspace).select_for_update().filter(source_kind="notification.envelope",
                source_id=row.envelope_id, recipient_id=row.envelope.recipient_id,
                source_metadata__delivery_id=row.pk).first()
            acceptance = log.source_metadata.get("canonical_acceptance") if log else None
            if log and (log.status == "sent" or acceptance == "accepted"):
                if log.status != "sent":
                    log.status, log.error, log.email_retryable = "sent", "", False
                    log.sent_at = log.sent_at or now
                    log.save(update_fields=["status", "error", "email_retryable", "sent_at", "updated_at"])
                if row.state not in SUCCESS:
                    from .notification_email_source import _finish_locked
                    from apps.audit import services as audit
                    from apps.operations.cloud_jobs.bounded import check
                    _finish_locked(log, audit, check)
                elif row.claim_until:
                    row.claim_until, row.next_attempt_at = None, None
                    row.save(update_fields=["claim_until", "next_attempt_at", "updated_at"])
                return None
            if acceptance in {"sending", "unknown"} and row.state not in SUCCESS:
                row.state, row.retryable, row.last_error = "held", False, "unknown_provider_outcome"
                row.claim_until, row.next_attempt_at = None, None
                row.save()
                return None
        if row.historical or row.state in SUCCESS | {"skipped", "held"}:
            if row.state in SUCCESS and row.claim_until and row.claim_until <= now:
                # A callback proved acceptance while this attempt's lease was live.
                # That is not an unknown outcome: progress never drops back to held,
                # but the stale lease is cleared so recovery stops re-selecting it.
                row.claim_until, row.next_attempt_at = None, None
                row.save(update_fields=["claim_until", "next_attempt_at", "updated_at"])
            return None
        if row.state == "failed" and not row.retryable:
            return None
        if row.claim_until and row.claim_until > now:
            return None
        if row.claim_until and row.claim_until <= now and row.channel in {"sms", "whatsapp", "native_push", "telegram", "slack", "mattermost", "discord"}:
            row.state, row.retryable, row.last_error = "held", False, "unknown_provider_outcome"
            row.claim_until, row.next_attempt_at = None, None
            row.save(update_fields=["state", "retryable", "last_error", "claim_until", "next_attempt_at", "updated_at"])
            return None
        if getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free" and row.claim_until is not None and row.channel != "email":
            return None  # Other free transports retain their unresolved lease.
        if row.attempt_count >= MAX_ATTEMPTS:
            row.state, row.retryable, row.claim_until, row.next_attempt_at = "failed", False, None, None
            row.last_error = "attempt_budget_exhausted"
            row.save()
            from .operation_failure_hooks import delivery as observe_delivery
            observe_delivery(row)
            return None
        if row.claim_until and row.claim_until <= now and row.channel != "email":
            row.ambiguous_count += 1
            if row.ambiguous_count >= 2:
                row.state, row.retryable, row.claim_until, row.next_attempt_at = "failed", False, None, None
                row.last_error = "timeout"
                row.save()
                from .operation_failure_hooks import delivery as observe_delivery
                observe_delivery(row)
                return None
        if row.next_attempt_at and row.next_attempt_at > now:
            return None
        row.claim_until = now + timedelta(minutes=5)
        row.attempt_count += 1
        if row.provider == "meta":
            # The next signed attempt has its own provider message. Old callbacks
            # cannot bind to it by ID or by their previous attempt reference.
            row.provider_id = ""
        row.save(update_fields=["claim_until", "provider_id", "attempt_count", "ambiguous_count", "updated_at"])
    return row


