"""Short delivery claim transaction; no provider I/O under a row lock."""
from copy import copy
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .messaging.legacy_probe import (
    WHATSAPP_FRESH_CLAIM,
    WHATSAPP_PROBE_DEADLINE,
    has_possible_wait_evidence,
    probe_deadline_passed,
)
from .models_contract import NotificationDelivery as Delivery
from .models_contract import NotificationEnvelope
from .notification_cutover import guarded
from .push_interrupted import resume
from .reminder_routing import lock_delivery_envelopes, supersede_unclaimed_fallback, whatsapp_settled
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS

WHATSAPP_OUTGOING_ATTEMPT = "whatsapp_outgoing_attempt"
WHATSAPP_HELD_CLAIM = "whatsapp_held_claim"
WHATSAPP_PREPARATION_FAILURES = "whatsapp_preparation_failures"
FALLBACK_HELD_CLAIM = "fallback_held_claim"


class PreparationInterrupted(Exception):
    """The worker lost its lease before it could submit a message."""


@guarded(sending=True)
def claim(delivery_id):
    from django.conf import settings
    from .notification_delivery import SUCCESS
    with transaction.atomic():
        rows = Delivery.objects.filter(pk=delivery_id)
        makerspace_id = rows.values_list("makerspace_id", flat=True).get()
        rows = rows.filter(makerspace_id=makerspace_id)
        lock_delivery_envelopes(rows, makerspace_ids=(makerspace_id,))
        row = rows.select_for_update().get()
        now = timezone.now()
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
        if row.claim_until and row.claim_until <= now and row.channel in {"sms", "whatsapp", "native_push", "telegram", "slack", "mattermost", "discord"} and not resume(row, now):
            if row.channel == "whatsapp":
                # A worker still in preparation can prove it never dispatched.
                # Save its lease without advertising an outgoing callback attempt.
                envelope = locked_whatsapp_envelope(row)
                envelope.routing_snapshot[WHATSAPP_HELD_CLAIM] = row.claim_until.isoformat()
                envelope.save(update_fields=["routing_snapshot"])
            elif row.single_route:
                envelope = row.envelope
                envelope.routing_snapshot[FALLBACK_HELD_CLAIM] = fallback_claim_identity(row)
                envelope.save(update_fields=["routing_snapshot"])
            row.state, row.retryable, row.last_error = "held", False, "unknown_provider_outcome"
            row.claim_until, row.next_attempt_at = None, None
            row.save(update_fields=["state", "retryable", "last_error", "claim_until", "next_attempt_at", "updated_at"])
            return None
        if row.single_route and row.channel not in {"whatsapp", "in_app"} and whatsapp_settled(row.envelope):
            supersede_unclaimed_fallback(row)
            return None
        if getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free" and row.claim_until is not None and row.channel != "email":
            return None  # Other free transports retain their unresolved lease.
        if row.attempt_count >= ENVELOPE_DELIVERY_MAX_ATTEMPTS:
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
        if row.channel == "whatsapp":
            snapshot = row.envelope.routing_snapshot
            if probe_deadline_passed(snapshot, now=now):
                skip_locked(row, "identity_unconfirmed")
                return None
            if (WHATSAPP_PROBE_DEADLINE not in snapshot and snapshot.get(WHATSAPP_FRESH_CLAIM) is not True
                    and not has_possible_wait_evidence(row)):
                # Record the live-barrier classification before spending the lease.
                envelope = locked_whatsapp_envelope(row)
                envelope.routing_snapshot[WHATSAPP_FRESH_CLAIM] = True
                envelope.save(update_fields=["routing_snapshot"])
        row.claim_until = now + timedelta(minutes=5)
        if retains_callback_identity(row):
            row.next_attempt_at = row.next_attempt_at or now
        else:
            row.attempt_count += 1
            if row.provider == "meta":
                row.next_attempt_at = None
        row.save(update_fields=["claim_until", "attempt_count", "ambiguous_count", "next_attempt_at", "updated_at"])
    return row


def retains_callback_identity(row):
    return row.channel == "whatsapp" and bool(row.provider_id)


def outgoing_attempt(row):
    if row.channel != "whatsapp":
        return row
    from .messaging.locks import lock_whatsapp_sender

    with transaction.atomic():
        lock_whatsapp_sender(row.sender_key)
        lock_delivery_envelopes(Delivery.objects.filter(pk=row.pk, makerspace_id=row.makerspace_id))
        current = Delivery.objects.select_for_update().filter(pk=row.pk, state=row.state,
            claim_until=row.claim_until, attempt_count=row.attempt_count).first()
        if current is None:
            return None
        # The envelope has one WhatsApp leg. Its routing snapshot can retain a
        # pending attempt across a crash without replacing the live callback ID.
        envelope = locked_whatsapp_envelope(current)
        outgoing = copy(row)
        outgoing.attempt_count += int(retains_callback_identity(row))
        envelope.routing_snapshot[WHATSAPP_OUTGOING_ATTEMPT] = {
            "attempt": outgoing.attempt_count, "claim_until": row.claim_until.isoformat(),
        }
        envelope.save(update_fields=["routing_snapshot"])
        return outgoing


def locked_whatsapp_envelope(row):
    # The caller already locked this envelope before acquiring deliveries.
    return NotificationEnvelope.objects.get(pk=row.envelope_id, makerspace_id=row.makerspace_id)


def finish_outgoing_attempt(envelope):
    snapshot = envelope.routing_snapshot
    outgoing = snapshot.pop(WHATSAPP_OUTGOING_ATTEMPT, None)
    held = snapshot.pop(WHATSAPP_HELD_CLAIM, None)
    if outgoing is not None or held is not None:
        envelope.save(update_fields=["routing_snapshot"])


def matches_held_claim(claimed, envelope):
    return claimed.claim_until is not None and (
        envelope.routing_snapshot.get(WHATSAPP_HELD_CLAIM) == claimed.claim_until.isoformat()
    )


def fallback_claim_identity(row):
    return {"delivery": row.pk, "attempt": row.attempt_count, "claim_until": row.claim_until.isoformat()}


def matches_outgoing_claim(claimed, envelope):
    if claimed.claim_until is None:
        return False
    attempt = claimed.attempt_count + int(retains_callback_identity(claimed))
    pending = envelope.routing_snapshot.get(WHATSAPP_OUTGOING_ATTEMPT)
    return pending == {"attempt": attempt, "claim_until": claimed.claim_until.isoformat()}


def preparation_exhausted(claimed, current, result, envelope):

    if envelope is None or result.dispatched or not result.retryable:
        return False
    snapshot = envelope.routing_snapshot
    failures = snapshot.get(WHATSAPP_PREPARATION_FAILURES, 0) + 1
    snapshot[WHATSAPP_PREPARATION_FAILURES] = failures
    envelope.save(update_fields=["routing_snapshot"])
    if claimed.claim_until and not retains_callback_identity(claimed):
        # The lease provisionally spent an attempt. No message was submitted.
        current.attempt_count -= 1
    return failures >= ENVELOPE_DELIVERY_MAX_ATTEMPTS


def finish_skipped(pk, reason, *, keep_held=False, claimed=None):
    from .notification_delivery import SUCCESS

    rows = Delivery.objects.filter(pk=pk).exclude(state__in=SUCCESS)
    if keep_held:
        rows = rows.exclude(state="held")
    if claimed is not None:
        rows = rows.filter(attempt_count=claimed.attempt_count, claim_until=claimed.claim_until)
    with transaction.atomic():
        tenant_ids = set(rows.values_list("makerspace_id", flat=True))
        rows = rows.filter(makerspace_id__in=tenant_ids)
        lock_delivery_envelopes(rows, makerspace_ids=tenant_ids)
        rows.update(state="skipped", last_error=reason, retryable=False, claim_until=None,
                    next_attempt_at=None, updated_at=timezone.now())


def skip_locked(row, reason):
    """Finish a delivery already locked by the caller, without locking its parents again."""
    row.state, row.last_error, row.retryable = "skipped", reason, False
    row.claim_until, row.next_attempt_at = None, None
    row.save(update_fields=["state", "last_error", "retryable", "claim_until", "next_attempt_at", "updated_at"])


def release_unsubmitted_probe(row):
    from .messaging.correlation import release_canonical_probe
    from .messaging.locks import lock_whatsapp_sender

    reservation = getattr(row, "probe_reservation", None)
    if reservation is not None:
        with transaction.atomic():
            lock_whatsapp_sender(row.sender_key)
            release_canonical_probe(row, reservation=reservation)


def defer_before_claim(delivery_id):
    from .messaging.correlation import preserve_legacy_probe_deadline
    from .notification_personal_quiet import defer

    pending_whatsapp = Delivery.objects.filter(Q(state="retrying") | Q(state="failed", retryable=True),
        pk=delivery_id, channel="whatsapp", historical=False, claim_until__isnull=True,
    ).select_related("envelope").first()
    snapshot = pending_whatsapp.envelope.routing_snapshot if pending_whatsapp is not None else {}
    if pending_whatsapp is not None and WHATSAPP_PROBE_DEADLINE not in snapshot:
        snapshot = preserve_legacy_probe_deadline(pending_whatsapp)
    return not probe_deadline_passed(snapshot or {}) and defer(delivery_id)


def claimed_before_cutoff(row):
    from .messaging.correlation import preserve_legacy_probe_deadline

    snapshot = row.envelope.routing_snapshot
    if WHATSAPP_PROBE_DEADLINE not in snapshot:
        snapshot = preserve_legacy_probe_deadline(row)
        if snapshot is None:
            raise PreparationInterrupted
        row.envelope.routing_snapshot = snapshot
    return not probe_deadline_passed(snapshot)


def prepare_claimed_whatsapp(row):
    from .messaging.correlation import claim_canonical_probe, canonical_probe_reservation
    from .messaging.locks import lock_whatsapp_sender

    with transaction.atomic():
        lock_whatsapp_sender(row.sender_key, makerspace_ids=(row.makerspace_id,))
        lock_delivery_envelopes(Delivery.objects.filter(pk=row.pk, makerspace_id=row.makerspace_id),
            makerspace_ids=(row.makerspace_id,))
        current = Delivery.objects.select_for_update().filter(pk=row.pk, state=row.state,
            attempt_count=row.attempt_count, claim_until=row.claim_until).first()
        if current is None:
            raise PreparationInterrupted
        outcome = claim_canonical_probe(current)
        row.probe_reservation = canonical_probe_reservation(current) if outcome == "probe" else None
        if outcome in {"confirmed", "probe"}:
            return True
        current.state = "retrying" if outcome == "wait" else "held" if outcome == "ambiguous" else "skipped"
        current.last_error = "identity_unconfirmed"
        current.claim_until = None
        current.retryable = outcome == "wait"
        if current.retryable:
            if not retains_callback_identity(row):
                current.attempt_count -= 1
            current.next_attempt_at = timezone.now() + timedelta(minutes=5)
        current.save()
        return False


