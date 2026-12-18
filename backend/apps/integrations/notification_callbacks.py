"""Authenticated provider facts update only the exact sender/generation/attempt."""
from django.db import transaction
from django.utils import timezone

from .models_contract import NotificationDelivery as Delivery
from .notification_cutover import guarded
from .notification_provider_references import remember
from .reminder_routing import lock_delivery_envelopes


def matches_provider_callback(row, attempt, provider_id):
    return (attempt is None or attempt == row.attempt_count) and (not row.provider_id or row.provider_id == provider_id)


@guarded(mutation=True)
def apply_callback(configuration, event, *, observation=None):
    """Only call with an event returned by this integration's verify_callback."""
    from .notification_delivery import RANK, SUCCESS, fallback_if_exhausted
    if configuration.channel == "whatsapp":
        from .notification_wa_callback_apply import apply_whatsapp_callback
        return apply_whatsapp_callback(configuration, event, observation=observation)
    if event.state not in RANK or not event.provider_id:
        return False
    with transaction.atomic():
        sender_key = getattr(configuration, "sender_key", "")
        rows = Delivery.objects.filter(
            makerspace=configuration.makerspace, channel=configuration.channel,
            provider=configuration.provider, integration_generation=configuration.generation,
            integration_identity=configuration.integration_identity,
        )
        if sender_key:
            rows = rows.filter(sender_key=sender_key)
        rows = rows.filter(pk=event.delivery_id) if event.delivery_id else rows.filter(provider_id=event.provider_id)
        candidates = list(rows.values_list("pk", flat=True))
        lock_delivery_envelopes(Delivery.objects.filter(pk__in=candidates, makerspace=configuration.makerspace),
            makerspace_ids=(configuration.makerspace.pk,))
        rows = rows.filter(pk__in=candidates).select_for_update(of=("self",)).order_by("pk")
        changed = False
        for row in rows:
            if not matches_provider_callback(row, event.delivery_attempt, event.provider_id):
                continue
            if observation and observation.get("phone_hash"):
                expected = row.recipient_phone_hash
                if not expected and row.endpoint_id:
                    from .messaging.protections import recipient_hash
                    expected = recipient_hash("phone", row.endpoint.destination)
                if expected and expected != observation["phone_hash"]:
                    continue
            if observation and not row.recipient_phone_hash and observation.get("phone_hash"):
                row.recipient_phone_hash = observation["phone_hash"]
                Delivery.objects.filter(pk=row.pk).update(recipient_phone_hash=row.recipient_phone_hash)
            from .notification_callback_times import provider_time
            moment = provider_time(event.provider_timestamp or (observation or {}).get("timestamp"))
            # Record facts even when a duplicate/lower-ranked status cannot change state.
            # updated_at and the ingress journal record observation time independently.
            facts = {"provider_id": event.provider_id, "updated_at": timezone.now()}
            row.provider_id = event.provider_id
            remember(row)
            if moment and event.state in {"accepted", "sent", "delivered", "read", "failed", "retrying"}:
                field = ("failed" if event.state == "retrying" else event.state) + "_at"
                facts[field] = getattr(row, field) or moment
            Delivery.objects.filter(pk=row.pk).update(**facts)
            # A read/delivered acknowledgement cannot be undone by a late failure.
            if event.state == "failed" and row.state in {"accepted", "sent", "held", "retrying"}:
                row.state, row.retryable = "failed", False
            elif RANK[event.state] > RANK[row.state] and event.state in SUCCESS:
                row.state, row.retryable = event.state, False
            else:
                continue
            row.next_attempt_at = None
            row.claim_until = None
            row.provider_id = event.provider_id
            row.save(update_fields=["state", "provider_id", "retryable", "next_attempt_at", "claim_until", "updated_at"])
            from .operation_failure_hooks import delivery as observe_delivery
            observe_delivery(row)
            from apps.audit.services import record
            record(None, "notification.delivery_observed", makerspace=row.makerspace, target=row,
                meta={"channel": row.channel, "state": row.state})
            changed = True
    if changed and event.state == "failed":
        for row in rows:
            fallback_if_exhausted(row.envelope)
        from .notification_outbox import enqueue
        for row in rows:
            transaction.on_commit(lambda pk=row.envelope_id: enqueue(pk), robust=True)
    return changed
