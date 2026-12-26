"""Reserve, dispatch and settle a provider refund without changing the terminal Payment."""

import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed, RefundProviderFailure
from apps.payments.models import Payment, Refund
from apps.payments.money import AmountNotCapturable, quantize_money, to_provider_minor_units
from apps.payments.providers import PaymentsUnavailable, RefundRequest, get_provider
from apps.payments.refund_dispatch_lookup import flag_duplicate_refund, follow_sent_refund
from apps.payments.refund_reversal import paid_after_all, record_late_failure, return_direct_refund
from apps.payments.resolution import source_for_payment
from apps.payments.unit_payer_scope import require_payer_in_scope
from apps.tenant_migration.gate_errors import SourceMigrationGateError
logger = logging.getLogger(__name__)
DISPATCH_LEASE = timedelta(minutes=5)
# Stripe can prune idempotency keys after 24 hours. Stop automatic retries well before that.
DISPATCH_RETRY_WINDOW = timedelta(hours=23)

def refund_payment(payment, *, amount, reason, actor, idempotency_key="", seat_ids=None):
    refund = _open_refund(payment, amount=amount, reason=reason, actor=actor, idempotency_key=idempotency_key,
                          seat_ids=seat_ids)
    refund, failed = dispatch_refund(refund, actor=actor)
    if failed:
        raise RefundProviderFailure(refund)
    return refund

def dispatch_refund(refund, *, actor, now=None):
    """Look up or send a provider refund outside row locks, then return (refund, failed)."""
    now = now or timezone.now()
    refund = Refund.objects.get(pk=refund.pk)
    last_attempt = refund.dispatch_attempted_at
    if (not refund.dispatch_requested or refund.status != Refund.Status.PENDING
            or refund.external_refund_id
            or (last_attempt and now - last_attempt < DISPATCH_LEASE)):
        return refund, refund.status == Refund.Status.FAILED
    if last_attempt is not None:
        decided = follow_sent_refund(refund, actor=actor, now=now, window=DISPATCH_RETRY_WINDOW)
        if decided is not None:
            return decided
    sent = _send_to_provider(refund, now)
    if sent is None:
        refund.refresh_from_db()
        return refund, refund.status == Refund.Status.FAILED
    result, failed = sent
    if failed is None or (failed and last_attempt is not None):
        # Keep ambiguous outcomes pending and reserved so a new key cannot refund the same money.
        return _record_unknown_outcome(refund.pk, actor), False
    if failed:
        refund = settle_refund(refund, external_refund_id=None, status=Refund.Status.FAILED, actor=actor,
                               only_current_attempt=True)
    else:
        refund = settle_refund(refund, external_refund_id=result.refund_id, status=result.status, actor=actor)
    return refund, failed and refund.status == Refund.Status.FAILED


def _record_unknown_outcome(refund_id, actor):
    """An in-flight provider refund needs its receipt even if the tenant freezes."""
    refund = Refund.objects.select_related("payment__makerspace").get(pk=refund_id)
    audit.record(actor, "payment.refund_requested", makerspace=refund.payment.makerspace, target=refund.payment,
                 meta={"payment_id": refund.payment_id, "refund_id": refund.pk,
                       "amount": str(refund.amount), "outcome_unknown": True})
    return refund


def _open_refund(payment, *, amount, reason, actor, idempotency_key="", seat_ids=None):
    from apps.payments.refund_places import name_places, places_for, refuse_smaller_case, same_places
    try:
        raw, amount = Decimal(amount), quantize_money(amount, payment.currency)
    except (InvalidOperation, TypeError, ValueError):
        raise RefundNotAllowed(gettext("Refund amount is invalid."), "refund_amount_invalid")
    if raw != amount:
        # Finer than the charge precision (a yen's decimals, a KWD fils): refuse, never round a refund.
        raise RefundNotAllowed(gettext("Refund amount is invalid for this currency."), "refund_amount_invalid")
    if amount <= 0:
        raise RefundNotAllowed(gettext("Refund amount must be positive."), "refund_amount_invalid")
    key = (idempotency_key or "").strip()
    if len(key) > 64:
        raise RefundNotAllowed(gettext("The Idempotency-Key is too long."), "idempotency_key_invalid")
    key_hash = sha256(key.encode()).hexdigest() if key else ""
    reason = (reason or "")[:255]
    with transaction.atomic():
        lock_makerspaces((payment.makerspace_id,), role="write")
        locked = (Payment.objects.select_for_update(of=("self",)).select_related("makerspace")
                  .get(pk=payment.pk, makerspace_id=payment.makerspace_id))
        require_payer_in_scope(actor, locked)
        if key_hash:
            prior = locked.refunds.filter(request_key_hash=key_hash).first()
            if prior is not None:
                if ((prior.amount, prior.reason, prior.created_by_id) != (amount, reason, actor.pk)
                        or not same_places(locked, prior, seat_ids)):
                    raise RefundCaseConflict(gettext("That Idempotency-Key was used for a different refund."),
                                             "idempotency_key_reused")
                return prior
        refuse_smaller_case(locked, amount, seat_ids)
        places = places_for(locked, amount, seat_ids=seat_ids)
        refund = open_refund_locked(locked, amount=amount, reason=reason, actor=actor, request_key_hash=key_hash)
        name_places(refund, places, actor=actor)
        return refund


def open_refund_locked(locked, *, amount, reason, actor, capture=None, request_key_hash=""):
    """Step 1 for a caller that already holds the Payment row lock.

    `amount` is a validated Decimal. Shared by the direct staff refund and a
    refund-case approval, so both apply the same status and balance rules.
    """
    if capture is None and locked.status != Payment.Status.PAID_ONLINE:
        # Offline charges are refunded through the core manual receipt service;
        # a provider cannot send back money it did not collect.
        raise RefundNotAllowed(gettext("Only payments settled online can be refunded through the provider."),
                               "refund_not_online")
    from apps.payments.refund_policy import capture_payment_key, precision_ok, refundable_balance
    if not precision_ok(amount, locked.currency):
        # Audit 0.12.0 C-2: JPY 0.50 passed the two-place check and was sent as 1 yen.
        raise RefundNotAllowed(gettext("Refund amount is invalid for this currency."), "refund_amount_invalid")
    if amount > refundable_balance(locked, capture=capture):
        raise RefundNotAllowed(gettext("Refund exceeds the refundable balance."), "refund_exceeds_balance")
    refund = Refund.objects.create(
        payment=locked, amount=amount, currency=locked.currency,
        provider=capture.provider if capture else locked.provider,
        capture_payment_key=capture_payment_key(capture.provider_payment_id) if capture else "",
        request_key_hash=request_key_hash,
        dispatch_requested=True,
        reason=(reason or "")[:255], created_by=actor,
    )
    from apps.payments.services_refund_cases import void_exhausted_cases
    if capture is None:
        void_exhausted_cases(locked, actor=actor, refund=refund)
    return refund

def _minor(refund):
    try:
        return to_provider_minor_units(refund.amount, refund.currency)
    except AmountNotCapturable as exc:
        raise PaymentsUnavailable("The refund amount is finer than the provider can move.") from exc


def _send_to_provider(refund, now):
    payment = refund.payment
    try:
        source = source_for_payment(payment)
        if source is None:
            raise PaymentsUnavailable("The payment's provider credentials are no longer configured.")
        from apps.payments.refund_policy import provider_capture_for_refund

        provider_payment_id = provider_capture_for_refund(refund)
        if not provider_payment_id:
            raise PaymentsUnavailable("The refund has no local provider capture.")
        provider = get_provider(payment.provider)
        request = RefundRequest(
            payment_id=provider_payment_id,
            # Integer minor units; a float here reconciles as a real money difference.
            amount_minor=_minor(refund),
            currency=refund.currency,
            reference=str(refund.pk),
            idempotency_key=f"payment-refund-{refund.pk}",
            metadata={"refund_id": refund.pk, "payment_id": payment.pk},
            # Connect uses direct charges: the platform fee was taken from this
            # charge, so it is returned pro rata. There is no transfer to reverse.
            refund_application_fee=(
                payment.stripe_provider == Payment.StripeProvider.CONNECT
                and (payment.stripe_application_fee_amount or 0) > 0
            ),
        )
        attempt_at = max(now, timezone.now())
        if refund.dispatch_attempted_at and attempt_at - (refund.first_sent_at or refund.created_at) >= DISPATCH_RETRY_WINDOW:
            return None
        with transaction.atomic():
            lock_makerspaces((payment.makerspace_id,), role="write")
            locked = Refund.objects.select_for_update().filter(
                pk=refund.pk, dispatch_requested=True, status=Refund.Status.PENDING,
                external_refund_id=refund.external_refund_id, dispatch_attempted_at=refund.dispatch_attempted_at,
            ).first()
            if locked is None:
                return None
            locked.dispatch_attempted_at = locked.last_sent_at = attempt_at
            locked.first_sent_at, locked.not_found_at = locked.first_sent_at or attempt_at, None
            locked.save(update_fields=["dispatch_attempted_at", "first_sent_at", "last_sent_at", "not_found_at"])
        refund.dispatch_attempted_at = attempt_at
        return provider.create_refund(source, request), False
    except (DatabaseError, ValidationError, SourceMigrationGateError):
        raise
    except Exception as exc:
        if outcome_unknown(exc):
            logger.warning("payment_refund_outcome_unknown", extra={"refund_id": refund.pk})
            return None, None
        if isinstance(exc, PaymentsUnavailable):
            logger.warning("payment_refund_provider_failed", extra={"refund_id": refund.pk})
        else:
            logger.exception("payment_refund_provider_error", extra={"refund_id": refund.pk})
        return None, True


def outcome_unknown(exc):
    """True when the provider may have acted: a network failure, timeout, 5xx or unreadable 2xx anywhere in the chain.

    A 4xx is a definitive refusal, and a local precondition (no credentials, no captured id)
    never reached the provider, so both stay FAILED and the balance is free to retry.
    """
    seen, current = set(), exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if getattr(current, "outcome_unknown", False) is True:
            return True
        status = getattr(current, "http_status", None)
        if status is None:
            status = getattr(current, "status", None)
        if isinstance(status, int) and not isinstance(status, bool):
            # A 2xx carried by an exception is an answer we could not read (Stripe's SDK raises
            # APIError on an unparseable 200): the provider accepted, so the outcome is unknown.
            if 200 <= status < 300:
                return True
            if status == 409:
                return True  # The provider may still be processing this idempotency key.
            if 400 <= status < 500:
                return False
            if status >= 500:
                return True
        if isinstance(current, (TimeoutError, ConnectionError, OSError)) or type(current).__name__ in (
                "APIConnectionError", "Timeout", "ReadTimeout", "ConnectTimeout"):
            return True
        current = current.__cause__ or current.__context__
    return False


def settle_refund(refund, *, external_refund_id, status, actor, only_current_attempt=False):
    """Settle a PENDING refund once, with the same receipt from dispatch or webhook."""
    from apps.payments.services_refund_cases import (approved_cases_for_refund, mark_approval_failed, notify_approved,
                                                    void_exhausted_cases,
                                                    approve_released_cases, released_cases_for_refund)
    with transaction.atomic():
        space = lock_makerspace(refund.payment.makerspace_id, role="write")
        Payment.objects.select_for_update().get(pk=refund.payment_id, makerspace=space)
        cases = approved_cases_for_refund(refund.pk)
        # Only a success that binds its provider id can be a released refund arriving late.
        released = (released_cases_for_refund(refund)
                    if status == Refund.Status.SUCCEEDED and not refund.external_refund_id else [])
        locked = Refund.objects.select_for_update(of=("self",)).select_related("payment__makerspace").get(pk=refund.pk)
        if only_current_attempt and (locked.dispatch_attempted_at != refund.dispatch_attempted_at
                                     or locked.external_refund_id):
            return locked
        fields = []
        if external_refund_id and not locked.external_refund_id:
            locked.external_refund_id = external_refund_id
            fields.append("external_refund_id")
        # A released refund the provider made after all: its id is bound here for the first time.
        late = bool(fields) and locked.status == Refund.Status.FAILED and status == Refund.Status.SUCCEEDED
        if locked.status != Refund.Status.PENDING and not late:
            if fields:
                locked.save(update_fields=fields)
            if status == Refund.Status.FAILED and locked.status == Refund.Status.SUCCEEDED:
                record_late_failure(locked, cases, actor=actor)
            return locked
        if status == Refund.Status.PENDING:
            if not fields:
                return locked
            locked.save(update_fields=fields)
            audit.record(
                actor, "payment.refund_requested", makerspace=locked.payment.makerspace, target=locked.payment,
                meta={"payment_id": locked.payment_id, "refund_id": locked.pk, "amount": str(locked.amount)},
            )
            notify_approved(cases)  # the provider accepted it; settlement follows by webhook
            return locked
        locked.status = status
        locked.settled_at = timezone.now()
        locked.save(update_fields=[*fields, "status", "settled_at"])
        action = "payment.refunded" if status == Refund.Status.SUCCEEDED else "payment.refund_failed"
        audit.record(
            actor, action, makerspace=locked.payment.makerspace, target=locked.payment,
            meta={"payment_id": locked.payment_id, "refund_id": locked.pk, "amount": str(locked.amount),
                  "currency": locked.currency},
        )
        if status == Refund.Status.SUCCEEDED:
            from apps.payments.documents import issue_credit_note
            issue_credit_note(locked, actor=actor)
            from apps.payments.notifications import notify_payment
            notify_payment(locked.payment, "refund_issued", refund=locked)
            if late:
                cases = approve_released_cases(released, locked, actor=actor)
            notify_approved(cases)
            if late:
                paid_after_all(locked, actor=actor)
                void_exhausted_cases(locked.payment, actor=actor, refund=locked)
                flag_duplicate_refund(locked, actor=actor)
        else:
            # Synchronous refusal or a later webhook: the approved case goes back to
            # staff for a retry or a decline (R2), whichever path reports the failure.
            mark_approval_failed(cases, locked, actor=actor)
            return_direct_refund(locked, cases, actor=actor)
        return locked
