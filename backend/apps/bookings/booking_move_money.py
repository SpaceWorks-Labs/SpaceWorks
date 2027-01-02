"""The debt of a moved booking follows its new quote (decision 2186), under the move's locks.

A pending booking holds only a frozen quote, which is frozen again. A confirmed booking's
unpaid charge is cancelled and a new one raised at the next `programme_generation` (amount,
tax and pricing snapshot of a charge are immutable). A settled charge, or one a payer can
still be paying, is never touched: the audit row carries both prices for staff. An unpaid
charge with only a checkout link is the one a STAFF move may replace, and only once the
provider confirms the checkout is closed (decision 2222).
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal

from django.db import connection, transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.payments.availability import online_payments_enabled
from apps.payments.checkout_coordination import settlement_in_progress
from apps.payments.checkout_expiry import forget_closed_checkout, live_checkout_url
from apps.payments.models import Payment
from apps.payments.reconciliation import cancel_pending
from apps.payments.reconciliation_rail import close_rail_unlocked
from apps.tenant_migration.gate_runtime import assert_write_allowed

from .models import Booking
from .service_payments import _schedule_checkout, raise_moved_charge


@dataclass(frozen=True)
class CurrentCharge:
    payment: Payment | None
    #: What the booking is priced at now (net of tax, like a quote).
    total: Decimal
    #: Settled, or a payer may be paying it right now: never edited.
    closed: bool
    #: Closed only by a checkout link, which a staff move may try to close.
    link_only: bool = False


def _paying_now(payment):
    return bool(
        payment.stripe_payment_intent_id or payment.external_payment_id
        or payment.online_rail == Payment.OnlineRail.NATIVE_PAYMENT_INTENT
        or settlement_in_progress(payment))


def _has_checkout(payment):
    return bool(live_checkout_url(payment) or payment.stripe_checkout_session_id or payment.external_order_id)


class CheckoutMustClose(Exception):
    """A linked charge can only be replaced once its page is closed, which happens outside the locks."""

    def __init__(self, payment_id):
        super().__init__(payment_id)
        self.payment_id = payment_id


_closed_rail = ContextVar("booking_move_closed_rail", default=None)


@contextmanager
def with_closed_rail(rail):
    token = _closed_rail.set(rail)
    try:
        yield
    finally:
        _closed_rail.reset(token)


def close_for_move(payment_id):
    """Call with no transaction open: the provider may take as long as it likes."""
    payment = Payment.objects.get(pk=payment_id)
    assert_write_allowed(payment.makerspace_id)
    return close_rail_unlocked(payment, require_remote_close=True)


@transaction.atomic
def release_closed_link(rail, actor):
    """The provider closed the page but the charge outlived the move (refused, or left as it was):
    forget the dead link and raise a fresh one, so the charge stays payable."""
    if not rail.closed:
        return
    makerspace_id = Payment.objects.values_list("makerspace_id", flat=True).get(pk=rail.payment_id)
    lock_makerspaces((makerspace_id,), role="write")
    payment = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=rail.payment_id)
    if payment.status != Payment.Status.PENDING or not rail.covers(payment) or not _has_checkout(payment):
        return
    payment.save(update_fields=[*forget_closed_checkout(payment), "updated_at"])
    audit.record(actor, "payment.checkout_expired", makerspace=payment.makerspace, target=payment,
                 meta={"reason": "booking_move"})
    if online_payments_enabled(payment.makerspace, "bookings"):
        _schedule_checkout(payment)


def current_charge(booking):
    payment = Payment.objects.select_for_update().filter(
        makerspace_id=booking.space.makerspace_id, subject_type=Payment.SubjectType.BOOKING,
        subject_id=booking.pk,
    ).order_by("-programme_generation", "-pk").first()
    if payment is not None and payment.status != Payment.Status.CANCELED:
        total = (payment.pricing_snapshot or {}).get("total") or payment.amount
        pending = payment.status == Payment.Status.PENDING
        busy, linked = _paying_now(payment), _has_checkout(payment)
        return CurrentCharge(payment, Decimal(str(total)), not pending or busy or linked,
                             link_only=pending and linked and not busy)
    frozen = (booking.pricing_snapshot or {}).get("total") if booking.status == Booking.Status.PENDING else None
    return CurrentCharge(payment, Decimal(str(frozen or 0)), False)


def _refreeze(booking, priced):
    snapshot = priced.to_snapshot(frozen_at="request")
    with connection.cursor() as cursor:
        # The database guard freezes a requested price; only this locked move may replace it.
        cursor.execute("SELECT set_config('app.allow_booking_reprice', 'on', true)")
        Booking.objects.filter(pk=booking.pk, status=Booking.Status.PENDING).update(pricing_snapshot=snapshot)
        cursor.execute("SELECT set_config('app.allow_booking_reprice', 'off', true)")
    booking.pricing_snapshot = snapshot


def apply(booking, actor, state, priced, *, staff=False):
    facts = {"old_price": str(state.total), "new_price": str(priced.total), "currency": priced.currency}
    if state.closed and not (staff and state.link_only):
        return {**facts, "money": "left_for_staff"}
    if booking.status == Booking.Status.PENDING:
        _refreeze(booking, priced)
        return {**facts, "money": "quote_refrozen"}
    if state.payment is not None and state.payment.status == Payment.Status.PENDING:
        rail = _closed_rail.get() if state.link_only else None
        if state.link_only and (rail is None or rail.payment_id != state.payment.pk):
            raise CheckoutMustClose(state.payment.pk)  # rolls the move back; the caller closes and retries
        cancelled = cancel_pending(
            makerspace=booking.space.makerspace, subject_type=Payment.SubjectType.BOOKING, subject_id=booking.pk,
            actor=actor, payment_id=state.payment.pk, pending_only=True, require_checkout_closed=state.link_only,
            rail=rail)
        if cancelled is None:  # the provider did not confirm the checkout is closed
            return {**facts, "money": "left_for_staff"}
    raise_moved_charge(booking, actor, priced, previous=state.payment)
    return {**facts, "money": "charge_replaced"}
