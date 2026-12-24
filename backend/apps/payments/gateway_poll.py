"""Gateway poll (lane L5, X18): catch what a missed webhook would have told us.

Every 5 minutes, both schedulers:
* open online attempts -- a pending charge with a live hosted page or native intent --
  are asked of the provider. A capture settles exactly as its webhook would
  (`online_settlement.settle_capture`, so flags and held receipts behave the same). An
  attempt still unpaid a week after it opened is closed and forgotten; the DEBT stays
  pending, it simply no longer has a stale link. Cancelled event charges with retained
  provider handles use a rotating page after refund polling. Unresolved attempts
  wait for the cursor to wrap on a later sweep.
* PENDING provider refunds -- ones a staff member already approved -- are asked for
  their status for 30 days and flagged once when still pending after a day. A refund whose
  create call had an UNKNOWN outcome (no provider id bound yet) is looked up at the provider
  by our refund id and bound/settled the same way; until it resolves it stays PENDING, so
  its amount stays reserved against the payment's balance. Settlement is idempotent
  (`settle_refund` no-ops on a final row), so a webhook racing the poll is harmless.

Polling never creates, approves or cancels a refund and never cancels a charge. It does
nothing when the payment rail is tombstoned.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_audited_rows, lock_makerspace
from apps.payments.event_payouts.tasks import page
from apps.payments.models import Payment, Refund

logger = logging.getLogger(__name__)
ABANDON_AFTER = timedelta(days=7)
REFUND_POLL_FOR = timedelta(days=30)
REFUND_FLAG_AFTER = timedelta(days=1)
UNBOUND_GRACE = timedelta(minutes=5)  # an in-flight dispatch is not an unknown outcome
BATCH = 200
CANCELLED_BATCH = 5


def run_gateway_poll(now=None, *, makerspace_id=None):
    from apps.accounts import rbac
    from apps.makerspaces.models import Makerspace
    from apps.separability.registry import runtime_active
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    counts = {"checkouts": 0, "refunds": 0, "skipped": 0, "failed": 0}
    if not runtime_active("payments_rail"):
        return {**counts, "rail": "tombstoned"}
    now = now or timezone.now()
    spaces = rbac.scope_for_scheduled_work(Makerspace.objects.all(), field="pk").order_by("pk")
    if makerspace_id is not None:
        spaces = spaces.filter(pk=makerspace_id)
    for space in spaces.iterator():
        try:
            with fanout_tenant_write(space.pk, operation="gateway_poll", counts=counts) as allowed:
                if not allowed:
                    continue
                counts["refunds"] += sum(1 for row in _pending_refunds(space, now) if _poll_refund(row, now))
                counts["checkouts"] += sum(1 for row in _open_attempts(space) if _poll_attempt(row, now))
        except Exception as exc:  # noqa: BLE001 - one tenant never stops the sweep
            counts["failed"] += 1
            logger.error("gateway_poll_tenant_failed", extra={"makerspace_id": space.pk,
                                                              "failure_type": type(exc).__name__})
    _poll_cancelled_event_page(spaces, now, counts, makerspace_id=makerspace_id)
    return counts


def _poll_cancelled_event_page(spaces, now, counts, *, makerspace_id):
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    attempts = _cancelled_event_attempts(spaces)
    key = "cancelled-checkout" if makerspace_id is None else f"cancelled:{makerspace_id}"
    for pk in page(key, attempts, limit=CANCELLED_BATCH):
        try:
            owner = attempts.filter(pk=pk).values_list("makerspace_id", flat=True).first()
            if owner is None:
                continue
            with fanout_tenant_write(owner, operation="gateway_poll", counts={}) as allowed:
                if not allowed:
                    continue
                row = attempts.select_related("makerspace").filter(pk=pk).first()
                if row is not None:
                    counts["checkouts"] += _poll_attempt(row, now)
        except Exception as exc:  # Advance past an individual checkout failure.
            counts["failed"] += 1
            logger.error("gateway_poll_cancelled_failed", extra={"payment_id": pk, "failure_type": type(exc).__name__})


def _open_attempts(space):
    live = (Q(stripe_checkout_session_id__isnull=False) | Q(external_order_id__isnull=False)
            | Q(stripe_payment_intent_id__isnull=False))
    rows = (Payment.objects.filter(makerspace=space, status=Payment.Status.PENDING,
                                   stripe_checkout_session_expired_at__isnull=True)
            .exclude(provider=Payment.Provider.UNCLAIMED).filter(live).select_related("makerspace"))
    return _poll_batch(rows, f"poll-open:{space.pk}")


def _confirmed_closures(makerspace_id, payment_id):
    return AuditLog.objects.filter(
        makerspace_id=makerspace_id, target_type="payments.payment", target_id=payment_id,
        action="payment.checkout_abandoned", meta__provider_confirmed_closed=True,
    )


def _cancelled_event_attempts(spaces):
    # The series-pass migration kept the handles on cancelled charges. A local
    # expiry timestamp can also mean we merely stopped polling a native attempt.
    live = Q(stripe_checkout_session_id__isnull=False) | Q(stripe_payment_intent_id__isnull=False) | Q(
        external_order_id__isnull=False,
    )
    closures = _confirmed_closures(OuterRef("makerspace_id"), Cast(OuterRef("pk"), output_field=CharField()))
    return (Payment.objects.filter(makerspace__in=spaces, status=Payment.Status.CANCELED,
                                   subject_type="event_order")
            .exclude(provider=Payment.Provider.UNCLAIMED).filter(live, ~Exists(closures)))


def _opened_at(payment):
    stamp = AuditLog.objects.filter(makerspace_id=payment.makerspace_id, action="payment.checkout_created",
                                    target_type="payments.payment", target_id=str(payment.pk)).order_by(
        "-created_at").values_list("created_at", flat=True).first()
    return stamp or payment.created_at


def _poll_attempt(payment, now):
    from apps.payments.resolution import source_for_payment
    from apps.payments_rail.provider_poll import poll_checkout

    source = source_for_payment(payment)
    if source is None:
        return False
    result = poll_checkout(payment, source)
    if result is not None and result.paid:
        return _settle(payment.pk, result)
    if result is not None and result.failed_page and payment.status == Payment.Status.PENDING:
        from apps.payments.checkout_expiry import release_polled_failure

        return release_polled_failure(payment.pk, result.failed_page, result.capture_id)
    if payment.status == Payment.Status.CANCELED:
        if result is not None and result.closed:
            return _record_confirmed_closure(payment.pk)
        return False
    if result is not None and now - _opened_at(payment) > ABANDON_AFTER:
        return _abandon(payment.pk, intent_id=result.capture_id)
    return False


def _settle(payment_id, result):
    from apps.payments.online_settlement import flag_terminal_capture, settle_capture
    from apps.payments.services_refund_webhooks import _record_once

    with transaction.atomic():
        maker_id = Payment.objects.values_list("makerspace_id", flat=True).get(pk=payment_id)
        lock_makerspace(maker_id, role="write")
        payment = Payment.objects.select_for_update(of=("self",)).get(pk=payment_id, makerspace_id=maker_id)
        late = payment.status == Payment.Status.CANCELED and payment.subject_type == "event_order"
        if payment.status != Payment.Status.PENDING and not late:
            return False
        event_id = f"poll:{payment.pk}:{result.capture_id}"
        if not _record_once(payment.makerspace, event_id, payment.provider):
            return False
        if late:
            flag_terminal_capture(payment, provider=payment.provider, capture_id=result.capture_id,
                                  event_id=event_id, minor=result.minor, currency=result.currency)
        else:
            settle_capture(payment, provider=payment.provider, capture_id=result.capture_id,
                           event_id=f"poll:{payment.pk}", polled=True,
                           minor=result.minor, currency=result.currency, method_label=result.method_label)
    return True


def _record_confirmed_closure(payment_id):
    with transaction.atomic():
        rows = Payment.objects.select_related("makerspace").filter(pk=payment_id)
        payment = lock_audited_rows(rows, role="write", of=("self",)).get()
        if payment.status != Payment.Status.CANCELED or _confirmed_closures(
            payment.makerspace_id, str(payment.pk),
        ).exists():
            return False
        # Keep the handles so a later provider webhook can still match the charge.
        audit.record(None, "payment.checkout_abandoned", makerspace=payment.makerspace, target=payment,
                     meta={"provider": payment.provider, "provider_confirmed_closed": True})
    return True


def _abandon(payment_id, *, intent_id=""):
    """Stop polling a week-old attempt. A hosted page's ids are forgotten only when nothing can
    still take money through it unmatched (PAY-REVIEW 0.12.0): the provider confirmed it closed.
    A processing debit keeps BOTH its page and intent so checkout cannot create a second
    payable attempt and replace the first debit's settlement anchor. Retry next sweep."""
    from apps.payments.checkout_expiry import forget_closed_checkout
    from apps.payments.reconciliation_rail import close_rail_unlocked

    # The provider is asked before the row is locked (decision 2198).
    seen = Payment.objects.get(pk=payment_id)
    rail = None
    if (seen.status == Payment.Status.PENDING and not seen.stripe_checkout_session_expired_at
            and seen.online_rail != Payment.OnlineRail.NATIVE_PAYMENT_INTENT):
        rail = close_rail_unlocked(seen)
    with transaction.atomic():
        rows = Payment.objects.select_related("makerspace").filter(pk=payment_id)
        payment = lock_audited_rows(rows, role="write", of=("self",)).get()
        if payment.status != Payment.Status.PENDING or payment.stripe_checkout_session_expired_at:
            return False
        if payment.online_rail == Payment.OnlineRail.NATIVE_PAYMENT_INTENT:
            # Payments audit 0.12.0: a native intent/order is the charge's only online rail
            # (`online_rail` is immutable). Cancelling it or forgetting its order id left a
            # member who reopened the app unable to pay online ever again, and a late
            # Razorpay capture of the retained order unmatched. Stop polling it only.
            payment.stripe_checkout_session_expired_at = timezone.now()
            payment.save(update_fields=["stripe_checkout_session_expired_at", "updated_at"])
        else:
            if rail is None or not rail.covers(payment):
                return False  # the attempt changed meanwhile; the next sweep looks again
            payment.stripe_checkout_session_expired_at = rail.expired_at
            closed = rail.closed
            keep_intent = bool(intent_id) and payment.provider == Payment.Provider.STRIPE
            if keep_intent and not payment.stripe_payment_intent_id:
                payment.stripe_payment_intent_id = intent_id
                payment.save(update_fields=["stripe_payment_intent_id", "updated_at"])
            if not closed:
                return False
            fields = forget_closed_checkout(payment)
            payment.save(update_fields=[*fields, "updated_at"])
        audit.record(None, "payment.checkout_abandoned", makerspace=payment.makerspace, target=payment,
                     meta={"provider": payment.provider})
    return True


def _pending_refunds(space, now):
    rows = (Refund.objects.filter(payment__makerspace=space, status=Refund.Status.PENDING, provider__in=("stripe", "razorpay"),
                                  created_at__gte=now - REFUND_POLL_FOR)
            .filter(Q(external_refund_id__isnull=False) | Q(created_at__lte=now - UNBOUND_GRACE))
            .select_related("payment__makerspace"))
    return _poll_batch(rows, f"poll-refund:{space.pk}")


def _poll_batch(rows, key):
    if not rows.exists():
        return rows.none()
    return rows.filter(pk__in=page(key, rows, limit=BATCH)).order_by("pk")


def _poll_refund(refund, now):
    from apps.payments.resolution import source_for_payment
    from apps.payments.services_refunds import settle_refund
    from apps.payments_rail.provider_poll import find_refund, poll_refund

    source = source_for_payment(refund.payment)
    if source is not None and not refund.external_refund_id:
        found = find_refund(refund, source)
        if found is not None:
            external_id, status = found
            settle_refund(refund, external_refund_id=external_id, status=status, actor=None)
            return status != Refund.Status.PENDING
        status = None
    else:
        status = poll_refund(refund, source) if source is not None else None
    if status in (Refund.Status.SUCCEEDED, Refund.Status.FAILED):
        settle_refund(refund, external_refund_id=refund.external_refund_id, status=status, actor=None)
        return True
    if now - refund.created_at > REFUND_FLAG_AFTER:
        _flag_pending_refund(refund)
    return False


@transaction.atomic
def _flag_pending_refund(refund):
    lock_makerspace(refund.payment.makerspace_id, role="write", no_key=True)
    if not AuditLog.objects.filter(
            makerspace_id=refund.payment.makerspace_id, action="payment.refund_pending_flagged",
            target_type="payments.payment", target_id=str(refund.payment_id), meta__refund_id=refund.pk).exists():
        audit.record(None, "payment.refund_pending_flagged", makerspace=refund.payment.makerspace,
                     target=refund.payment, meta={"refund_id": refund.pk, "provider": refund.provider})
