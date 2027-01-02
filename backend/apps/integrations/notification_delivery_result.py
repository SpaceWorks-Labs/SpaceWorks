"""Apply delivery results after the provider call.

WhatsApp result-application table. Each cell is (state, probe, callback identity).

Current state / claim | Accepted | Ambiguous | Unstructured message POST 5xx | Dispatched final rejection | Dispatched retryable rejection | Undispatched cutoff | Undispatched retryable preparation failure | Undispatched final
--------------------- | -------- | --------- | ----------------------------- | -------------------------- | ------------------------------ | ------------------- | ------------------------------------------- | ------------------
Retrying, retryable failed, or skipped / matching | A K D | H K D | H K D | F R D | T R D | S R P | B R P | F* R P
Sweep hold / matching | A K D | = K N | = K N | F R D | T R D | S R P | B R P | F* R P
Other hold / matching | A K D | = K N | = K N | = R N | = R N | = R P | = R P | = R P
Success or terminal failed / matching | = K N | = K N | = K N | = R N | = R N | = R P | = R P | = R P
Any state / stale | = K P | = K P | = K P | = K P | = K P | = R P | = R P | = R P

A = accepted (sent for builtin), H = held, F = terminal failed, S = skipped
with identity_unconfirmed, T = retrying within the provider-attempt budget or F,
B = retrying within the preparation and provider budgets or F. F* is skipped
with the local refusal code for changed eligibility/installation, or
transport_suppressed for explicit local suppression. "=" keeps state.
A structured 5xx is a dispatched retryable rejection.
The free deployment records a matching ambiguous non-success as failed with
acceptance_uncertain and retains any unresolved lease.

K keeps the probe. R releases only the exact captured reservation under the
sender lock. Even a stale undispatched result proves that this worker never
submitted its probe. P preserves the callback identity. D records the dispatched
attempt and its provider ID (empty for a rejection). N does so only for a retry
that retained a previous callback identity. A callback for the result's own
attempt takes precedence over the worker response.

D. Only handing the message POST (text or document) to the HTTP transport
counts as dispatch. Quota, outgoing registration, live-target checks and media
upload are preparation. Retryable preparation failures, including exceptions,
use the bounded preparation budget even when the exact lease was swept. A
live lease, persisted outgoing claim, or matching sweep marker identifies the
worker. The sweep marker alone does not admit a new callback attempt.

C. Both webhook routes apply status through the same delivery lock. Verify
the recipient, phone and alias before any delivery write. Delivered/read from
an exact historical reference settle the delivery and clear its retry without
changing its current attempt or provider ID. Message submission also checks
for a positive acknowledgement after preparation. Other facts apply only to the
current attempt, the maximum of the persisted outgoing attempt and the row
attempt. An older fact is processed without modifying the delivery.

Callback rule / routing state | Verified delivered or read
----------------------------- | --------------------------
C2 / single route with an unclaimed, never-attempted fallback | Settle WhatsApp, keep its historical callback identity, and skip the fallback as superseded_by_delivery before taking the live slot.
C2 / single route with a scheduled fallback retry after definite non-acceptance, no outstanding claim | Apply the same skip and preserve the fallback attempt count and provider identity.
C2 / single route with an outstanding claim, acceptance, or an unresolved fallback outcome | Keep the fallback and record the WhatsApp fact with single_route=False. The index counts single_route rows in every state except failed and skipped.
C2 / claimed fallback later returns a definitive refusal after WhatsApp settles | Record the refusal and skip the fallback as superseded_by_delivery. No further fallback attempt may be selected.
C2 / sweep-held fallback later returns a definitive refusal for its saved claim after WhatsApp settles | Apply the same skip and refusal audit. An unmatched claim leaves the hold intact.

F. If the document POST dispatched and the text fallback was refused locally,
keep the dispatched document result and its provider code.
"""
from datetime import timedelta
from random import randint

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.operations.cloud_jobs import bounded

from .models_contract import NotificationDelivery as Delivery
from .notification_delivery_claim import (
    FALLBACK_HELD_CLAIM,
    fallback_claim_identity,
    finish_outgoing_attempt,
    finish_skipped,
    locked_whatsapp_envelope,
    matches_held_claim,
    matches_outgoing_claim,
    preparation_exhausted,
    retains_callback_identity,
)
from .notification_provider_references import remember
from .notification_providers import safe_error
from .reminder_routing import lock_delivery_envelopes, whatsapp_settled
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS


def record_result(row, result):
    from .messaging.correlation import release_canonical_probe
    from .messaging.locks import lock_whatsapp_sender
    from .notification_delivery import SUCCESS, fallback_if_exhausted
    from .operation_failure_hooks import delivery as observe_delivery

    bounded.check()
    whatsapp = row.channel == "whatsapp"
    ambiguous = result.ambiguous and (not whatsapp or result.dispatched)
    rejected = whatsapp and result.dispatched and not (result.accepted or ambiguous or result.provider_id)
    reservation = getattr(row, "probe_reservation", None)
    with transaction.atomic():
        if whatsapp:
            lock_whatsapp_sender(row.sender_key, makerspace_ids=(row.makerspace_id,))
        lock_delivery_envelopes(Delivery.objects.filter(pk=row.pk, makerspace_id=row.makerspace_id),
            makerspace_ids=(row.makerspace_id,))
        current = Delivery.objects.select_for_update().get(pk=row.pk)
        if whatsapp and not result.dispatched:
            release_canonical_probe(row, reservation=reservation)
        if current.attempt_count != row.attempt_count:
            return current
        if current.state == "skipped" and current.last_error == "superseded_by_delivery":
            return current
        envelope = locked_whatsapp_envelope(current) if whatsapp else None
        matching_sweep = False
        if whatsapp:
            matching_dispatch = matches_outgoing_claim(row, envelope)
            matching_sweep = (current.state == "held" and current.last_error == "unknown_provider_outcome"
                              and (matching_dispatch or matches_held_claim(row, envelope)))
            if current.claim_until != row.claim_until and not (
                current.claim_until is None and (matching_dispatch or matching_sweep)
            ):
                return current
            if matching_dispatch or matching_sweep:
                finish_outgoing_attempt(envelope)
        if (current.single_route and current.channel not in {"whatsapp", "in_app"}
                and current.state in {"retrying", "held", "failed"}
                and (current.state != "failed" or current.retryable)
                and not (result.accepted or ambiguous or result.provider_id or current.ambiguous_count)
                and row.claim_until is not None):
            envelope = current.envelope
            swept_fallback = (current.state == "held" and current.last_error == "unknown_provider_outcome"
                              and current.claim_until is None
                              and envelope.routing_snapshot.get(FALLBACK_HELD_CLAIM) == fallback_claim_identity(row))
            live_fallback = current.state != "held" and current.claim_until == row.claim_until
            if (live_fallback or swept_fallback) and whatsapp_settled(envelope):
                if swept_fallback:
                    del envelope.routing_snapshot[FALLBACK_HELD_CLAIM]
                    envelope.save(update_fields=["routing_snapshot"])
                return _record_superseded_refusal(current, result)
        if not whatsapp and result.error_code == "skipped":
            finish_skipped(row.pk, "transport_suppressed", keep_held=True, claimed=row)
            return Delivery.objects.get(pk=row.pk)
        retained = retains_callback_identity(row)
        if not retained and current.provider == "meta" and current.provider_id and current.claim_until is None:
            # A callback already resolved this attempt.
            return current
        if retained and result.dispatched:
            current.attempt_count += 1
            current.provider_id = result.provider_id
        if (getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free"
                and current.channel not in {"email", "telegram", "slack", "mattermost", "discord"} and ambiguous and current.state not in SUCCESS):
            bounded.check()
            current.state, current.retryable = "failed", False
            current.next_attempt_at, current.last_error = None, "acceptance_uncertain"
            current.ambiguous_count += 1
            # Keep claim_until as an unresolved receipt, regardless of its age.
            current.save(update_fields=["state", "retryable", "next_attempt_at", "last_error",
                                        "ambiguous_count", "provider_id", "attempt_count", "updated_at"])
            remember(current)
            observe_delivery(current)
            return current
        if (current.channel == "email" and result.error_code == "email_deferred"
                and current.state not in SUCCESS):
            # The durable EmailLog owns provider attempts; waiting for quota is not a personal attempt.
            bounded.check()
            current.state, current.retryable = "retrying", True
            current.claim_until, current.last_error = None, "email_deferred"
            current.attempt_count = max(0, current.attempt_count - 1)
            current.next_attempt_at = timezone.now() + timedelta(minutes=10)
            current.save(update_fields=["state", "retryable", "claim_until", "last_error",
                                        "attempt_count", "next_attempt_at", "updated_at"])
            return current
        resolves_hold = result.accepted or (matching_sweep and (rejected or not result.dispatched))
        if (current.state in SUCCESS or (current.state == "failed" and not current.retryable)
                or (current.state == "held" and not resolves_hold)):
            if retained and result.dispatched:
                current.save(update_fields=["provider_id", "attempt_count", "updated_at"])
                remember(current)
            if rejected:
                # A prior attempt can settle the delivery while this retry's
                # unconfirmed probe still belongs to the rejected request.
                release_canonical_probe(current, reservation=reservation)
            return current
        local_skip = whatsapp and not result.dispatched and result.error_code in {
            "identity_unconfirmed", "skipped", "live_eligibility_changed", "integration_changed",
        }
        current.claim_until = None
        if not whatsapp or result.dispatched:
            current.provider_id = result.provider_id or current.provider_id
        current.ambiguous_count += int(ambiguous)
        addressed_hold = ambiguous and current.channel in {
            "sms", "whatsapp", "native_push", "telegram", "slack", "mattermost", "discord", "email",
        }
        prep_exhausted = preparation_exhausted(row, current, result, envelope)
        retry = (result.retryable and not addressed_hold and not prep_exhausted
                 and current.attempt_count < ENVELOPE_DELIVERY_MAX_ATTEMPTS and current.ambiguous_count < 2)
        if local_skip:
            current.state, current.retryable = "skipped", False
        elif result.accepted:
            current.state, current.retryable = ("sent" if current.provider == "builtin" else "accepted"), False
        elif addressed_hold:
            current.state, current.retryable = "held", False
        else:
            current.state, current.retryable = ("retrying" if retry else "failed"), retry
        if local_skip:
            current.last_error = "transport_suppressed" if result.error_code == "skipped" else result.error_code
        else:
            current.last_error = "" if result.accepted else safe_error(result)
        if result.accepted:
            current.accepted_at = current.accepted_at or timezone.now()
            if current.state == "sent":
                current.sent_at = current.sent_at or current.accepted_at
        elif current.state == "failed":
            current.failed_at = current.failed_at or timezone.now()
        delay = min(max(result.retry_after or 0, 30 * 2 ** current.attempt_count + randint(0, 30)), 3600)
        current.next_attempt_at = timezone.now() + timedelta(seconds=delay) if current.retryable else None
        current.save()
        remember(current)
        if rejected:
            release_canonical_probe(current, reservation=reservation)
    observe_delivery(current)
    if current.state == "failed" or (matching_sweep and local_skip):
        fallback_if_exhausted(current.envelope)
    return current


def _record_superseded_refusal(row, result):
    from apps.audit.services import record

    row.state, row.last_error, row.retryable = "skipped", "superseded_by_delivery", False
    row.claim_until, row.next_attempt_at = None, None
    row.failed_at = row.failed_at or timezone.now()
    row.save(update_fields=["state", "last_error", "retryable", "claim_until", "next_attempt_at", "failed_at", "updated_at"])
    record(None, "notification.delivery_observed", makerspace=row.makerspace, target=row,
        meta={"channel": row.channel, "state": row.state, "provider_code": safe_error(result)})
    return row
