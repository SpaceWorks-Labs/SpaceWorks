"""Reuse mail/inbox/push transports with an explicit personal audience."""
from apps.core.lock_order import enter_pii_fence, lock_makerspaces

from .notification_providers import ProviderResult
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS


def send_builtin(delivery, rendered):
    envelope = delivery.envelope
    if delivery.channel == "email":
        from apps.hardware_requests.notifications_p2_email import render_email
        rendered = render_email(envelope, rendered)
        from .dispatch import dispatch_email
        from .timing_dispatch import RELEASING
        # The envelope already handled quiet hours/digest and source eligibility.
        # Deferring again in EmailLog would detach the message from that authority.
        token = RELEASING.set(True)
        try:
            log = dispatch_email(makerspace=envelope.makerspace,
                to_email=envelope.recipient.email, recipient_id=envelope.recipient_id,
                feature=envelope.feature, stream=envelope.stream, event=envelope.event,
                audience=envelope.audience, subject=rendered.get("subject", "Space Works"),
                source_kind="notification.envelope", source_id=envelope.pk,
                source_metadata={"delivery_id": delivery.pk},
                text_body=rendered.get("text", ""), html_body=rendered.get("html", ""), sync=True)
        finally:
            RELEASING.reset(token)
        if log is None:
            return ProviderResult(False, error_code="skipped")
        if getattr(log, "_deduplicated", False) and log.status not in {"sent", "skipped"}:
            from .tasks import _claim_log
            from .dispatch_delivery import _deliver
            token = RELEASING.set(True)
            try:
                claimed = _claim_log(log.pk)
                if claimed is not None:
                    _deliver(claimed)
            finally:
                RELEASING.reset(token)
        log.refresh_from_db()
        return _email_result(log)
    if delivery.channel == "in_app":
        from apps.notifications.inbox import write_envelope_inbox
        row = write_envelope_inbox(envelope, rendered)
        return ProviderResult(True, f"inbox:{row.pk}")
    if delivery.channel == "native_push":
        return _push(delivery, rendered)
    return ProviderResult(False, error_code="not_configured")


def _email_result(log):
    acceptance = log.source_metadata.get("canonical_acceptance")
    if log.status == "sent" or acceptance == "accepted":
        return ProviderResult(True, f"email:{log.pk}")
    if log.status == "skipped":
        return ProviderResult(False, error_code="skipped")
    legacy_unknown = ("canonical_admission" not in log.source_metadata and acceptance is None
        and (log.attempts > 0 or log.status == "sending"))
    if acceptance in {"sending", "unknown"} or legacy_unknown:
        return ProviderResult(False, f"email:{log.pk}", error_code="unknown_provider_outcome", ambiguous=True)
    if log.email_retryable:
        return ProviderResult(False, f"email:{log.pk}", retryable=True,
            error_code="email_deferred" if log.status == "pending" else "provider_error")
    return ProviderResult(False, f"email:{log.pk}", error_code="provider_error")


_native_push_sender = None


def register_native_push_sender(sender):
    """P registers its per-device lease adapter from AppConfig.ready()."""
    global _native_push_sender
    if _native_push_sender is not None and _native_push_sender is not sender:
        raise ValueError("Duplicate native-push envelope adapter")
    _native_push_sender = sender


def _push(delivery, rendered):
    if _native_push_sender is None:
        return ProviderResult(False, error_code="not_configured")
    return _native_push_sender(delivery, rendered)


class CanonicalAcceptanceUncertain(Exception):
    pass


def reserve_email_log(values, *, reason):
    """Serialize the immutable delivery identity before reserving mail/quota."""
    from django.db import transaction
    from .models_contract import NotificationDelivery
    from .models_email import EmailLog
    from .dispatch_outbox import _reserve_email, _create_email_log
    from .document_email_dispatch import reserve_document_log
    from .reminder_routing import lock_delivery_envelopes
    if values["source_kind"] != "notification.envelope":
        return False, None
    with transaction.atomic():
        space = values["makerspace"]
        tenant_ids = (space.pk,) if space is not None else ()
        enter_pii_fence(tenant_ids)
        lock_makerspaces(tenant_ids, role="write", serialize=True, for_pii=True)
        rows = NotificationDelivery.objects.filter(
            pk=values["source_metadata"]["delivery_id"], channel="email",
            envelope_id=values["source_id"], makerspace=values["makerspace"],
            envelope__recipient_id=values["recipient_id"])
        lock_delivery_envelopes(rows)
        row = rows.select_for_update(of=("self",)).get()
        from .notification_resolution import policy_rows
        existing = policy_rows(EmailLog, row.makerspace).filter(source_kind="notification.envelope",
            source_id=row.envelope_id, recipient_id=values["recipient_id"],
            source_metadata__delivery_id=row.pk).first()
        if existing is not None:
            from .dispatch_admit import quota_refusal_is_terminal
            if (existing.status == "failed" and existing.source_metadata.get("canonical_admission") == "held"
                    and not quota_refusal_is_terminal(existing)):
                existing = _reserve_email({**values, "held_intent": existing})
                _admission(existing)
            existing._deduplicated = True
            return True, existing
        handled, log = reserve_document_log(values, reason=reason)
        if not handled:
            log = _create_email_log(**values, status="skipped", error=reason) if reason else _reserve_email(values)
        if log is not None:
            _admission(log)
        return True, log


def _admission(log):
    log.source_metadata = {**log.source_metadata,
        "canonical_admission": "reserved" if log.status == "pending" else "held"}
    log.save(update_fields=["source_metadata", "updated_at"])


def claim_email_attempt(log):
    """Commit the uncertainty marker before I/O; no expiring SMTP lease can resend."""
    from django.db import transaction
    from .models_email import EmailLog
    if log.source_kind != "notification.envelope":
        return True
    with transaction.atomic():
        lock_makerspaces((log.makerspace_id,), role="write", pii_tenants=())
        from .notification_resolution import policy_rows
        current = policy_rows(EmailLog, log.makerspace).select_for_update().get(pk=log.pk,
            source_kind="notification.envelope", source_id=log.source_id, recipient_id=log.recipient_id,
            source_metadata__delivery_id=log.source_metadata["delivery_id"])
        if current.status == "skipped" and current.error == "superseded_by_delivery":
            from .delivery_lease import LeaseLost
            raise LeaseLost(log.pk)
        acceptance = current.source_metadata.get("canonical_acceptance")
        if current.status == "sent" or acceptance == "accepted":
            return False
        legacy_unknown = ("canonical_admission" not in current.source_metadata and acceptance is None
            and (current.attempts > 0 or current.status == "sending"))
        uncertain = acceptance in {"sending", "unknown"} or legacy_unknown
        if not uncertain and current.source_metadata.get("canonical_admission") == "held":
            raise ValueError("canonical_quota_not_admitted")
        current.source_metadata = {**current.source_metadata,
            "canonical_acceptance": "unknown" if legacy_unknown else acceptance if uncertain else "sending"}
        if uncertain:
            current.email_retryable = False
        current.save(update_fields=["source_metadata", "email_retryable", "updated_at"])
        log.source_metadata, log.email_retryable = current.source_metadata, current.email_retryable
    if uncertain:
        raise CanonicalAcceptanceUncertain()
    return True


def settle_email_attempt(log, acceptance):
    from django.db import transaction
    from .models_email import EmailLog
    if log.source_kind != "notification.envelope":
        return
    with transaction.atomic():
        lock_makerspaces((log.makerspace_id,), role="write", pii_tenants=())
        from .notification_resolution import policy_rows
        current = policy_rows(EmailLog, log.makerspace).select_for_update().get(pk=log.pk,
            source_kind="notification.envelope", source_id=log.source_id, recipient_id=log.recipient_id,
            source_metadata__delivery_id=log.source_metadata["delivery_id"])
        # A duplicate worker cannot overwrite another worker's proved acceptance.
        if current.source_metadata.get("canonical_acceptance") == "accepted":
            return
        current.source_metadata = {**current.source_metadata, "canonical_acceptance": acceptance}
        current.email_retryable = acceptance == "rejected" and current.attempts + 1 < ENVELOPE_DELIVERY_MAX_ATTEMPTS
        current.save(update_fields=["source_metadata", "email_retryable", "updated_at"])
        log.source_metadata, log.email_retryable = current.source_metadata, current.email_retryable
