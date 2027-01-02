"""Bind all document EmailLog representations to the persisted intent decision."""
from django.db import transaction

from apps.core.lock_order import enter_pii_fence, lock_makerspaces
from .document_email_history import scoped
from .document_email_state import decide, envelope_identity, live_reason


def direct_eligible(space_id, recipient_id, reference, envelope=None):
    if envelope is not None:
        from .notification_resolution import eligible
        return eligible(envelope)
    from apps.payments.document_delivery import authorized_document, DocumentDeliveryError
    try:
        authorized_document(reference, makerspace_id=space_id, recipient_id=recipient_id)
    except DocumentDeliveryError:
        return False
    return True


def allow_document_attempt(log):
    """Existing-log workers retry only their persisted owner; unknown legacy is inert."""
    from .models_contract import NotificationEnvelope
    if log.event != "document_issued" or log.source_kind not in {
        "notification.direct", "notification.envelope", "payments.document",
    }:
        return True
    if log.source_kind == "payments.document":
        identity = dict(makerspace_id=log.makerspace_id, document_id=log.source_id,
                        recipient_id=log.recipient_id, intent_key=log.source_metadata.get("p2_direct", ""))
    else:
        envelope = scoped(NotificationEnvelope, log.makerspace_id).filter(pk=log.source_id,
            source_kind="payments.document", event="document_issued", recipient_id=log.recipient_id).first()
        if envelope is None:
            return True  # Non-document behaviour stays with its own source adapter.
        identity = envelope_identity(envelope)
    if not identity["intent_key"] or not identity["recipient_id"]:
        return False
    owner = "envelope" if log.source_kind == "notification.envelope" else "direct"
    owner_id = log.source_metadata.get("delivery_id") if owner == "envelope" else log.pk
    return decide(**identity, event="attempt", owner_kind=owner, owner_id=owner_id).allowed


@transaction.atomic
def reserve_document_log(values, *, reason):
    from .models_contract import NotificationEnvelope
    from .dispatch_outbox import _reserve_email, _create_email_log
    kind, metadata = values["source_kind"], values["source_metadata"]
    if values["event"] != "document_issued" or kind not in {
        "notification.direct", "notification.envelope", "payments.document",
    }:
        return False, None
    space, user_id = values["makerspace"], values["recipient_id"]
    if space is None:
        return False, None
    envelope = None
    if kind != "payments.document":
        envelope = scoped(NotificationEnvelope, space.pk).filter(pk=values["source_id"],
            source_kind="payments.document", event="document_issued", recipient_id=user_id).first()
        if envelope is None:
            return False, None  # A different notification family's old behaviour is unchanged.
        identity = envelope_identity(envelope)
    else:
        identity = dict(makerspace_id=space.pk, document_id=values["source_id"],
                        recipient_id=user_id, intent_key=metadata.get("p2_direct", ""))

    enter_pii_fence((space.pk,))
    lock_makerspaces((space.pk,), role="lock_only", serialize=True, for_pii=True)

    def insert():
        return (_create_email_log(**values, status="skipped", error=reason) if reason else _reserve_email(values))

    if kind == "notification.envelope":
        # The delivery is already the owner (including the 515 reserved-then-off race).
        result = decide(**identity, event="attempt", owner_kind="envelope",
                        owner_id=metadata.get("delivery_id"), perform=insert)
        return True, result.value
    # The approval and subsequent quota reservation share this transaction.
    from apps.accounts.models import User
    user = User.objects.get(pk=user_id)
    generation = metadata.get("document_generation")
    check = lambda: direct_eligible(space.pk, user_id, metadata.get("document"), envelope)
    if generation is None:
        # Legacy public compatibility caller: this invocation itself is explicit.
        result = decide(**identity, event="approve", reason=lambda: live_reason(space, user), eligible=check)
        generation = result.intent.generation
    result = decide(**identity, event="reserve", generation=generation, owner_kind="direct",
                    reason=lambda: live_reason(space, user), eligible=check,
                    perform=lambda: _reserve_email(values))
    if result.value is not None:
        return True, result.value
    if reason:
        skipped = decide(**identity, event="skip_log", generation=generation,
            perform=lambda retained_reason: _create_email_log(**values, status="skipped", error=retained_reason))
        if skipped.value is not None:
            return True, skipped.value
    # Replays return the owned row for compatibility, but can never enqueue or charge again.
    if result.intent.state == "sent" and result.intent.owner_kind == "envelope":
        return True, None
    log = result.intent.email_log
    if log is not None:
        log._deduplicated = True
    return True, log
