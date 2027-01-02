"""Settle PENDING refunds from provider webhooks, idempotently.

Split from `services_webhooks` because that module sits at the file ceiling; the
idempotency helpers it shares with this one live here and are re-exported there.
Only refunds this deployment raised are settled: a refund made in a vendor dashboard
has no `Refund` row and no staff actor, so it is logged and left for reconciliation
to notice through the provider, never invented locally.
"""

import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q

from apps.core.ascii_int import ascii_int
from apps.core.lock_order import lock_makerspace
from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, BOTH, permitted
from apps.payments.models import Payment, ProcessedStripeEvent, Refund
from apps.payments.money import to_minor_units
from apps.payments.provider_values import provider_value as _value
from apps.payments.refund_policy import capture_payment_key, original_capture_id
from apps.payments.services_refunds import settle_refund
from apps.payments.unbooked_money import razorpay_money, report_unbooked, stripe_money

logger = logging.getLogger(__name__)

STRIPE_REFUND_EVENT_TYPES = frozenset(
    {"charge.refunded", "charge.refund.updated", "refund.created", "refund.updated", "refund.failed"}
)
_STRIPE_STATUSES = {
    "succeeded": Refund.Status.SUCCEEDED,
    "failed": Refund.Status.FAILED,
    "canceled": Refund.Status.FAILED,
}


def _record_once(makerspace, event_id, provider=Payment.Provider.STRIPE):
    """Claim an event id, scoped by provider.

    Two vendors can mint the same event id; without the provider in the key the second
    one would be swallowed as a duplicate and a real charge would never settle.
    """
    try:
        ProcessedStripeEvent.objects.create(
            makerspace=makerspace, provider=provider, stripe_event_id=event_id
        )
    except IntegrityError:
        return False
    return True


def claim_razorpay_event(makerspace, event):
    """Claim a verified Razorpay delivery by its id AND by its signed body (PAY-REVIEW 0.12.0).

    `X-Razorpay-Event-Id` is outside the HMAC, so a captured body replayed under a fresh id
    passed the id check. Settlement was already state-idempotent; this closes the rest (a
    repeated failure notice). A second claim that collides aborts the caller's transaction,
    which then returns without writing, so the id claim rolls back with it.
    """
    if not _record_once(makerspace, event.event_id, Payment.Provider.RAZORPAY):
        return False
    digest = getattr(event, "body_sha256", "")
    return not digest or _record_once(makerspace, f"sha256:{digest}", Payment.Provider.RAZORPAY)


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def apply_stripe_refund_event(makerspace, event, *, provider, connected_account_id=None):
    event_id, event_type = _value(event, "id"), _value(event, "type")
    obj = _value(_value(event, "data") or {}, "object") or {}
    intent_id = _value(obj, "payment_intent")
    entries = _stripe_refund_entries(event_type, obj)
    money = stripe_money(event)
    if not event_id or not intent_id or not (entries or money):
        return None
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        payments = Payment.objects.select_for_update().filter(
            makerspace=makerspace,
            provider=Payment.Provider.STRIPE,
            stripe_provider=provider,
        ).filter(Q(stripe_payment_intent_id=intent_id) | _capture_match(Payment.Provider.STRIPE, intent_id))
        if connected_account_id is not None:
            payments = payments.filter(stripe_connected_account_id=connected_account_id)
        payment = payments.first()
        if payment is None:
            report_unbooked(makerspace, money)
            return None
        if not entries or not _record_once(makerspace, event_id):
            return None
        return _settle_entries(payment, entries, capture_id=intent_id, money=money)


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def apply_razorpay_refund_event(makerspace, event):
    """`event` is a providers.base.WebhookEvent carrying a refund id."""
    if not event.event_id or not event.refund_id or not event.payment_id:
        return None
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        payment = (
            Payment.objects.select_for_update()
            .filter(
                makerspace=makerspace,
                provider=Payment.Provider.RAZORPAY,
            )
            .filter(Q(external_payment_id=event.payment_id) | _capture_match(Payment.Provider.RAZORPAY, event.payment_id))
            .first()
        )
        if payment is None:
            report_unbooked(makerspace, razorpay_money(event))
            return None
        if not claim_razorpay_event(makerspace, event):
            return None
        status = {
            "succeeded": Refund.Status.SUCCEEDED,
            "failed": Refund.Status.FAILED,
        }.get(event.refund_status, Refund.Status.PENDING)
        return _settle_entries(
            payment, [(event.refund_id, status, event.refund_amount_minor, event.refund_metadata)],
            capture_id=event.payment_id, money=razorpay_money(event),
        )


def _stripe_refund_entries(event_type, obj):
    """External refund id, status, minor amount and refund metadata for each event entry."""
    if event_type == "charge.refunded":
        refunds = _value(_value(obj, "refunds") or {}, "data") or []
    elif event_type in STRIPE_REFUND_EVENT_TYPES:
        refunds = [obj]
    else:
        return []
    entries = []
    for refund in refunds:
        refund_id = _value(refund, "id")
        if not refund_id:
            continue
        status = _STRIPE_STATUSES.get(_value(refund, "status") or "", Refund.Status.PENDING)
        entries.append((refund_id, status, int(_value(refund, "amount") or 0), _value(refund, "metadata")))
    return entries


def _capture_match(provider, capture_id):
    return Q(pk__in=Refund.objects.filter(
        provider=provider, capture_payment_key=capture_payment_key(capture_id),
    ).values("payment_id"))


def _settle_entries(payment, entries, *, capture_id, money=None):
    settled = []
    for external_id, status, amount_minor, metadata in entries:
        row = _match_refund(payment, external_id, amount_minor, capture_id=capture_id, metadata=metadata,
                            succeeded=status == Refund.Status.SUCCEEDED)
        if row is None:
            logger.warning(
                "payment_refund_unmatched",
                extra={"payment_id": payment.pk, "provider": payment.provider},
            )
            if status != Refund.Status.FAILED:  # money returned at the provider that no refund here records
                report_unbooked(payment.makerspace, money, matched=True)
            continue
        settled.append(
            settle_refund(row, external_refund_id=external_id, status=status, actor=None)
        )
    return settled or None


def _match_refund(payment, external_id, amount_minor, *, capture_id=None, metadata=None, succeeded=False):
    """Prefer a bound provider id, then the local refund and payment ids returned by the rail."""
    rows = Refund.objects.select_for_update().filter(payment=payment, provider=payment.provider)
    if capture_id:
        anchors = [capture_payment_key(capture_id)]
        if capture_id == original_capture_id(payment):
            anchors.append("")
        rows = rows.filter(capture_payment_key__in=anchors)
    bound = rows.filter(external_refund_id=external_id).first()
    if bound is not None:
        return bound
    unbound = rows.filter(external_refund_id__isnull=True, status=Refund.Status.PENDING)
    local_id = _value(metadata, "refund_id")
    local_payment_id = _value(metadata, "payment_id")
    if local_id is not None or local_payment_id is not None:
        if ascii_int(local_payment_id) != payment.pk or (refund_pk := ascii_int(local_id)) is None:
            return None
        row = unbound.filter(pk=refund_pk).first()
        if row is None and succeeded:
            # Released as never made, and made after all. By our own ids only, never by amount.
            row = rows.filter(pk=refund_pk, external_refund_id__isnull=True, status=Refund.Status.FAILED,
                              dispatch_requested=True, last_sent_at__isnull=False).first()
        return row if row is not None and to_minor_units(row.amount, row.currency) == amount_minor else None
    if getattr(settings, "PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING", False):
        return None
    if amount_minor:
        unbound = [
            row for row in unbound.order_by("created_at", "pk")
            if to_minor_units(row.amount, row.currency) == amount_minor
        ]
        return unbound[0] if unbound else None
    return unbound.order_by("created_at", "pk").first()
