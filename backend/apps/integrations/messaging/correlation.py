"""Callers hold the WhatsApp sender lock unless the operation acquires it."""
from django.utils import timezone

from apps.audit.services import record
from apps.integrations.models import MessagingRecipientAlias, MessagingRecipientCorrelation

from .legacy_probe import (
    PROBE_WINDOW,
    UNCLAIMED_PROBE_DEADLINE,
    UNKNOWN_PROBE_DEADLINE,
    WHATSAPP_FRESH_CLAIM,
    WHATSAPP_PROBE_DEADLINE,
    legacy_probe_deadline,
    probe_deadline_passed,
)
from .protections import unmapped_alias_suppressions


def claim_probe(delivery, phone_hash, *, reclaimed=False):
    now = timezone.now()
    row, created = MessagingRecipientCorrelation.objects.select_for_update().get_or_create(
        channel="whatsapp", sender_key=delivery.sender_key, phone_hash=phone_hash,
        defaults={"probe_delivery": delivery, "probe_started_at": now})
    if created:
        record(None, "messaging.probe_claimed", makerspace=delivery.makerspace, target=row, meta={"fields": ["state", "probe_delivery"]})
    if row.state == "blocked":
        return "blocked"
    if row.state == "confirmed":
        return "confirmed"
    if row.probe_started_at and row.probe_started_at <= now - PROBE_WINDOW:
        return "expired"
    if row.probe_delivery_id != delivery.pk:
        return "wait"
    # A crashed probe may already have reached Meta. Never resubmit it blindly.
    if not created and reclaimed:
        return "ambiguous"
    return "probe"


def map_alias(sender_key, alias_hash, phone_hash):
    if alias_hash and phone_hash:
        row, _ = MessagingRecipientAlias.objects.update_or_create(channel="whatsapp", sender_key=sender_key,
            alias_hash=alias_hash, defaults={"phone_hash": phone_hash})
        record(None, "messaging.alias_correlated", target=row, meta={"fields": ["phone_hash"]})


def release_probe(delivery):
    """Release only a definitively unsubmitted probe, under sender/delivery locks."""
    rows = MessagingRecipientCorrelation.objects.filter(channel="whatsapp", sender_key=delivery.sender_key,
        phone_hash=delivery.recipient_phone_hash, state="probing", probe_delivery=delivery)
    if rows.delete()[0]:
        record(None, "messaging.probe_released", makerspace=delivery.makerspace,
               meta={"delivery_id": delivery.pk, "fields": ["probe_delivery"]})


def confirm_probe(delivery, *, alias_hash="", phone_hash=""):
    addressed = delivery.recipient_phone_hash
    if not addressed or (phone_hash and phone_hash != addressed):
        return
    # Only a callback for our request may assert its alias/phone relationship.
    if alias_hash:
        map_alias(delivery.sender_key, alias_hash, addressed)
        delivery.recipient_alias_hash = alias_hash
    row = MessagingRecipientCorrelation.objects.select_for_update().filter(channel="whatsapp",
        sender_key=delivery.sender_key, phone_hash=addressed, probe_delivery=delivery).first()
    if row is None or row.state == "blocked":
        return
    if alias_hash or (phone_hash == addressed and not unmapped_alias_suppressions(delivery.sender_key).exists()):
        row.state = "confirmed"
        row.alias_known = row.alias_known or bool(alias_hash)
        row.confirmed_at = row.confirmed_at or timezone.now()
        row.save(update_fields=["state", "alias_known", "confirmed_at"])
        record(None, "messaging.probe_confirmed", makerspace=delivery.makerspace, target=row,
               meta={"fields": ["state", "alias_known", "confirmed_at"]})


def _persist_probe_deadline(envelopes, deadline):
    envelope = envelopes.get()
    envelope.routing_snapshot.pop(WHATSAPP_FRESH_CLAIM, None)
    envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = deadline
    envelope.save(update_fields=["routing_snapshot"])
    return envelope.routing_snapshot


def _canonical_envelopes(delivery):
    from apps.accounts import rbac

    from ..models_contract import NotificationEnvelope

    return rbac.scope_notification_policy(NotificationEnvelope.objects.all(),
        makerspace_id=delivery.makerspace_id).filter(pk=delivery.envelope_id)


def _canonical_identity(delivery):
    return {"channel": "whatsapp", "sender_key": delivery.sender_key, "phone_hash": delivery.recipient_phone_hash}


def preserve_legacy_probe_deadline(delivery):
    """Persist the bound or skip an unknown deadline before retryable preparation."""
    from django.db import transaction

    from ..models_contract import NotificationDelivery
    from ..notification_delivery_claim import skip_locked
    from ..reminder_routing import lock_delivery_envelopes
    from .locks import lock_whatsapp_sender

    with transaction.atomic():
        lock_whatsapp_sender(delivery.sender_key)
        lock_delivery_envelopes(NotificationDelivery.objects.filter(pk=delivery.pk, makerspace_id=delivery.makerspace_id))
        current = NotificationDelivery.objects.select_for_update().filter(
            pk=delivery.pk, makerspace_id=delivery.makerspace_id, sender_key=delivery.sender_key,
            state=delivery.state, attempt_count=delivery.attempt_count, claim_until=delivery.claim_until,
        ).first()
        if current is None:
            return None
        envelopes = _canonical_envelopes(current)
        snapshot = envelopes.values_list("routing_snapshot", flat=True).get()
        if snapshot.get(WHATSAPP_FRESH_CLAIM) is not True and WHATSAPP_PROBE_DEADLINE not in snapshot:
            probe = MessagingRecipientCorrelation.objects.select_for_update().filter(**_canonical_identity(current)).first()
            deadline = legacy_probe_deadline(current, probe, current_attempt=current.claim_until is not None)
            if deadline is not UNCLAIMED_PROBE_DEADLINE:
                snapshot = _persist_probe_deadline(envelopes, deadline)
                if deadline == UNKNOWN_PROBE_DEADLINE:
                    skip_locked(current, "identity_unconfirmed")
        return snapshot


def claim_canonical_probe(delivery):
    """Caller holds sender lock. Legacy unresolved probes remain an exposure barrier."""
    if delivery.state == "held":
        return "ambiguous"
    if delivery.historical or delivery.state not in {"retrying", "failed"} or (
        delivery.state == "failed" and not delivery.retryable
    ):
        return "expired"
    now = timezone.now()
    envelopes = _canonical_envelopes(delivery)
    snapshot = envelopes.values_list("routing_snapshot", flat=True).get()
    identity = _canonical_identity(delivery)
    correlations = MessagingRecipientCorrelation.objects.select_for_update()
    row = correlations.filter(**identity).first()
    if row is not None and row.state == "probing" and row.probe_notification_delivery_id == delivery.pk:
        return "ambiguous"
    if snapshot.get(WHATSAPP_FRESH_CLAIM) is not True and WHATSAPP_PROBE_DEADLINE not in snapshot:
        deadline = legacy_probe_deadline(delivery, row, current_attempt=True)
        if deadline is not UNCLAIMED_PROBE_DEADLINE:
            snapshot = _persist_probe_deadline(envelopes, deadline)
    if probe_deadline_passed(snapshot, now=now):
        delivery.next_attempt_at = None
        return "expired"
    deadline = snapshot.get(WHATSAPP_PROBE_DEADLINE)
    if row is None:
        correlations.create(
            **identity, probe_notification_delivery=delivery, probe_started_at=now)
        if deadline is None:
            _persist_probe_deadline(envelopes, (now + PROBE_WINDOW).isoformat())
        return "probe"
    if row.state == "blocked":
        return "blocked"
    if row.state == "confirmed":
        if deadline is not None and (not row.confirmed_at or probe_deadline_passed(snapshot, now=row.confirmed_at)):
            return "expired"
        if WHATSAPP_PROBE_DEADLINE not in snapshot:
            _persist_probe_deadline(envelopes, None)
        return "confirmed"
    if row.probe_started_at and row.probe_started_at <= now - PROBE_WINDOW:
        # An older snapshot may still carry the enqueue-based cutoff for a
        # pre-expired probe. Retain that bound for deliveries that already have it.
        enqueue_deadline = delivery.created_at + PROBE_WINDOW
        if deadline is not None and (
            deadline != enqueue_deadline.isoformat() or row.probe_started_at + PROBE_WINDOW > delivery.created_at
        ):
            return "expired"
        row.probe_delivery_id = None
        row.probe_notification_delivery = delivery
        row.probe_started_at = now
        row.save(update_fields=["probe_delivery", "probe_notification_delivery", "probe_started_at"])
        if deadline is None:
            _persist_probe_deadline(envelopes, (now + PROBE_WINDOW).isoformat())
        record(None, "messaging.probe_expired", makerspace=delivery.makerspace, target=row)
        return "probe"
    if deadline is None:
        _persist_probe_deadline(envelopes, ((row.probe_started_at or now) + PROBE_WINDOW).isoformat())
    return "wait"


def reset_correlation(sender_key, phone_hash, observed_at):
    from django.db.models import Q

    return bool(MessagingRecipientCorrelation.objects.filter(
        channel="whatsapp", sender_key=sender_key, phone_hash=phone_hash,
    ).filter(Q(state="blocked") | Q(state="probing", probe_started_at__lte=observed_at)).delete()[0])


def _canonical_probes(delivery):
    return MessagingRecipientCorrelation.objects.filter(**_canonical_identity(delivery),
        state="probing", probe_notification_delivery=delivery)


def canonical_probe_reservation(delivery):
    return _canonical_probes(delivery).values_list("pk", "probe_started_at").get()


def release_canonical_probe(delivery, *, reservation):
    """Release only this claim's definitively rejected or unsubmitted probe."""
    if reservation is not None:
        pk, started_at = reservation
        _canonical_probes(delivery).filter(pk=pk, probe_started_at=started_at).delete()


def confirm_canonical_probe(delivery, *, alias_hash="", phone_hash=""):
    """Only a provider-correlated delivery can establish a phone/BSUID alias."""
    addressed = delivery.recipient_phone_hash
    if not addressed or (phone_hash and phone_hash != addressed):
        return
    if alias_hash:
        map_alias(delivery.sender_key, alias_hash, addressed)
        delivery.recipient_alias_hash = alias_hash
    row = MessagingRecipientCorrelation.objects.select_for_update().filter(sender_key=delivery.sender_key,
        phone_hash=addressed, probe_notification_delivery=delivery).first()
    if row is None or row.state == "blocked":
        return
    if alias_hash or (phone_hash == addressed and not unmapped_alias_suppressions(delivery.sender_key).exists()):
        row.state, row.confirmed_at = "confirmed", row.confirmed_at or timezone.now()
        row.alias_known = row.alias_known or bool(alias_hash)
        row.save(update_fields=["state", "confirmed_at", "alias_known"])
