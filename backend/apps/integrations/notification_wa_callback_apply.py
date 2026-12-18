"""Apply authenticated WhatsApp status facts to the exact locked delivery."""
from datetime import timedelta
from functools import partial

from django.db import transaction

from apps.core.lock_order import lock_domain_parent
from django.db.models import Q
from django.utils import timezone

from .messaging.correlation import confirm_canonical_probe
from .messaging.locks import lock_whatsapp_sender
from .messaging.protections import recipient_hash
from .models_contract import NotificationDelivery as Delivery
from .models_contract import NotificationEnvelope
from .models_cutover import NotificationProviderReference
from .models_endpoints import ChannelConfiguration
from .models_messaging_consent import MessagingRecipientAlias
from .notification_callback_times import provider_time
from .notification_cutover import guarded
from .notification_delivery_claim import (
    WHATSAPP_OUTGOING_ATTEMPT,
    finish_outgoing_attempt,
    locked_whatsapp_envelope,
)
from .notification_provider_references import remember
from .notification_wa_meta_http import error_result
from .reminder_routing import (
    DEAD, is_single_route, lock_delivery_envelopes, mark_whatsapp_settled, supersede_unclaimed_fallback,
)
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS

POSITIVE = {"delivered", "read"}
WHATSAPP_FALLBACK_PENDING = "whatsapp_fallback_pending"


@guarded(mutation=True)
def apply_whatsapp_callback(configuration, event, *, observation=None, received_at=None):
    from .notification_delivery import RANK

    sender = getattr(configuration, "sender_key", "")
    if not sender or not event.provider_id or event.state not in RANK:
        return False
    observation = observation or {}
    with transaction.atomic():
        space_id = configuration.makerspace.pk
        lock_whatsapp_sender(sender, makerspace_ids=(space_id,))
        lock_delivery_envelopes(makerspace_ids=(space_id,))
        config_id = getattr(configuration, "pk", None)
        if event.opt_out and config_id:
            # Destination STOP retains its configuration-before-delivery lock order.
            configs = lock_domain_parent((space_id,), ChannelConfiguration.objects.all(), role="write", strength="key_share")
            config_id = configs.filter(pk=config_id).values_list("pk", flat=True).first()
        reference = NotificationProviderReference.objects.filter(
            provider=configuration.provider, sender_key=sender, provider_id=event.provider_id,
        ).first()
        if reference and (reference.ambiguous or reference.makerspace_reference != configuration.makerspace.pk
                          or reference.generation != configuration.generation):
            return False
        rows = Delivery.objects.filter(
            makerspace=configuration.makerspace, channel="whatsapp", provider=configuration.provider,
            sender_key=sender, integration_generation=configuration.generation,
            integration_identity=configuration.integration_identity,
        )
        delivery_id = event.delivery_id or (reference.delivery_reference if reference else None)
        rows = rows.filter(pk=delivery_id) if delivery_id else rows.filter(provider_id=event.provider_id)
        candidates = list(rows.values_list("pk", "envelope_id")[:2])
        if len(candidates) != 1:
            return False
        (row_id, envelope_id), = candidates
        rows = rows.filter(pk=row_id)
        lock_delivery_envelopes(rows)
        wanted = Q(pk__in=rows.order_by().values("pk"))
        if event.state in POSITIVE:
            wanted |= Q(single_route=True) & ~Q(pk=row_id) & ~Q(state__in=DEAD)
        locked = {leg.pk: leg for leg in Delivery.objects.filter(wanted, envelope_id=envelope_id,
            makerspace_id=space_id).order_by("pk").select_for_update(of=("self",))}
        row = locked.pop(row_id, None)
        if row is None:
            return False
        phone = _verified_recipient(row, event, observation, reference, config_id)
        if phone is None:
            return False
        envelope = locked_whatsapp_envelope(row)
        fallback = next(iter(locked.values()), None) if row.single_route and row.state in DEAD else None
        pending = envelope.routing_snapshot.get(WHATSAPP_OUTGOING_ATTEMPT, {})
        current = max(row.attempt_count, pending.get("attempt", 0))
        attempt = _callback_attempt(row, event, reference, pending, current)
        if attempt is None:
            return False
        historical = attempt < current
        if historical and event.state not in POSITIVE:
            return True
        if attempt < row.attempt_count and reference is None:
            # A signed token identifies the attempt. Once it has been replaced,
            # the durable provider-ID binding proves which message belonged to it.
            return False
        moment = provider_time(event.provider_timestamp or observation.get("timestamp"))
        if event.opt_out and config_id:
            from .notification_destination_events import apply_destination_event
            apply_destination_event(configuration, event, decision_at=moment or received_at)
        terminal = _apply_fact(row, envelope, event, attempt, historical, phone, observation, moment, fallback)
        if terminal and envelope.source_kind != "migration.history":
            # The sweep can recover a commit whose callback never ran.
            envelope.routing_snapshot[WHATSAPP_FALLBACK_PENDING] = True
            envelope.save(update_fields=["routing_snapshot"])
            transaction.on_commit(partial(_enqueue_fallback, envelope), robust=True)
    return True


def _enqueue_fallback(envelope):
    from .notification_outbox import enqueue

    if reserve_pending_fallback(envelope):
        enqueue(envelope.pk)


@guarded(mutation=True)
def reserve_pending_fallback(envelope):
    from apps.tenant_migration.gate_runtime import tenant_write

    from .notification_delivery import fallback_if_exhausted

    pending = NotificationEnvelope.objects.filter(pk=envelope.pk, makerspace_id=envelope.makerspace_id,
        **{f"routing_snapshot__{WHATSAPP_FALLBACK_PENDING}": True})
    with tenant_write(envelope.makerspace_id):
        if not lock_delivery_envelopes(envelopes=pending, makerspace_ids=(envelope.makerspace_id,)):
            return False
        current = pending.get()
        fallback_if_exhausted(current)
        current.routing_snapshot.pop(WHATSAPP_FALLBACK_PENDING)
        current.save(update_fields=["routing_snapshot"])
    return True


def _verified_recipient(row, event, observation, reference, config_id):
    if reference and reference.delivery_reference != row.pk:
        return None
    if event.endpoint_id is not None and event.endpoint_id != row.endpoint_id:
        return None
    observed_phone, alias = observation.get("phone_hash", ""), observation.get("alias_hash", "")
    addressed = row.recipient_phone_hash
    if row.endpoint_id:
        endpoint = row.endpoint
        if (endpoint.user_id != row.envelope.recipient_id or endpoint.makerspace_id != row.makerspace_id
                or (config_id and endpoint.configuration_id != config_id)):
            return None
        addressed = addressed or recipient_hash("phone", endpoint.destination)
    reference_phone = reference.phone_hash if reference else ""
    if len({value for value in (addressed, reference_phone, observed_phone) if value}) > 1:
        return None
    addressed = addressed or reference_phone or observed_phone
    if alias:
        if row.recipient_alias_hash and alias != row.recipient_alias_hash:
            return None
        mapped = MessagingRecipientAlias.objects.filter(channel="whatsapp", sender_key=row.sender_key,
            alias_hash=alias).values_list("phone_hash", flat=True).first()
        if mapped and mapped != addressed:
            return None
    return addressed


def _callback_attempt(row, event, reference, pending, current):
    attempt = event.delivery_attempt
    if reference:
        if attempt is not None and attempt != reference.attempt:
            return None
        attempt = reference.attempt
    elif attempt is None:
        # Twilio's signed status URL identifies the delivery, but carries no attempt.
        if row.provider_id != event.provider_id and (row.provider_id or not event.delivery_id):
            return None
        attempt = row.attempt_count
    if attempt < 0 or attempt > current:
        return None
    if attempt > row.attempt_count:
        if (row.provider != "meta" or row.historical or event.provider_id == row.provider_id
                or (row.claim_until and pending.get("claim_until") != row.claim_until.isoformat())):
            return None
    elif attempt == row.attempt_count and row.provider_id and row.provider_id != event.provider_id:
        return None
    elif attempt < row.attempt_count and event.provider_id == row.provider_id:
        return None
    return attempt


def _apply_fact(row, envelope, event, attempt, historical, phone, observation, moment, fallback):
    from .notification_delivery import RANK, SUCCESS

    state = event.state
    failure = _meta_failure(row, state, observation)
    if failure is not None:
        state = "retrying" if failure.retryable and not row.historical else "failed"
    first_response = row.state == "retrying" and row.claim_until and (
        not row.next_attempt_at or attempt > row.attempt_count
    )
    retry = state == "retrying" and (row.state in {"accepted", "sent", "held"} or first_response)
    if retry and attempt >= ENVELOPE_DELIVERY_MAX_ATTEMPTS:
        state, retry = "failed", False
    terminal = state == "failed" and row.state in {"accepted", "sent", "held", "retrying"}
    progress = state in SUCCESS and RANK[state] > RANK[row.state]
    if state in POSITIVE and (progress or row.state in POSITIVE) and (row.single_route or is_single_route(envelope)):
        mark_whatsapp_settled(envelope)
    fields = {"updated_at"}
    if not historical:
        if attempt > row.attempt_count or (state in POSITIVE and not row.provider_id):
            finish_outgoing_attempt(envelope)
        if attempt > row.attempt_count:
            row.next_attempt_at = None
            fields.add("next_attempt_at")
        row.attempt_count, row.provider_id = attempt, event.provider_id
        fields.update({"attempt_count", "provider_id"})
    if not row.recipient_phone_hash and phone:
        row.recipient_phone_hash = phone
        fields.add("recipient_phone_hash")
    if not historical:
        remember(row)
    if observation:
        confirm_canonical_probe(row, alias_hash=observation.get("alias_hash", ""),
            phone_hash=observation.get("phone_hash", ""))
        fields.add("recipient_alias_hash")
    if moment and state in SUCCESS | {"retrying", "failed"}:
        field = ("failed" if state == "retrying" else state) + "_at"
        setattr(row, field, getattr(row, field) or moment)
        fields.add(field)
    if failure is not None and (retry or terminal or (state == "failed" and row.state == "failed")):
        row.last_error = failure.error_code
        fields.add("last_error")
    if observation.get("billed_segments") is not None and not historical:
        row.billed_segments = observation["billed_segments"]
        fields.add("billed_segments")
    if retry or terminal or progress:
        row.state, row.retryable, row.claim_until = state, retry, None
        row.next_attempt_at = (timezone.now() + timedelta(seconds=min(30 * 2 ** attempt, 3600))) if retry else None
        fields.update({"state", "retryable", "claim_until", "next_attempt_at"})
    if fallback is not None and not supersede_unclaimed_fallback(fallback):
        # Keep the fallback's in-flight or recorded outcome. WhatsApp's
        # positive fact still settles the reminder without owning the slot.
        row.single_route = False
        fields.add("single_route")
    row.save(update_fields=fields)
    if retry or terminal or progress:
        from apps.audit.services import record
        from .operation_failure_hooks import delivery as observe_delivery
        observe_delivery(row)
        record(None, "notification.delivery_observed", makerspace=row.makerspace, target=row,
            meta={"channel": row.channel, "state": row.state})
    return terminal


def _meta_failure(row, state, observation):
    # Previously journaled Meta transient failures already carry the retrying state.
    if row.provider != "meta" or state not in {"failed", "retrying"}:
        return None
    code = observation.get("error_code", "")
    if isinstance(code, str) and code.isascii() and code.isdigit() and len(code) <= 16:
        return error_result(400, {"error": {"code": int(code)}})
    return error_result(400, {})
