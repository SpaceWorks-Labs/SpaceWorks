"""Giving money for one place back over every charge that took it (backend-B14-r6 F1).

The first ticket's charge holds the place's own part; each paid ticket-type change holds its
difference, on the charge of the person who paid it (`place_money`). A cheaper ticket and a
cancellation give back newest change first, one refund case per charge, never more than that
charge still holds for this place. Nothing here moves money: staff approve every case.
"""

from decimal import Decimal
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.payments.refund_policy import FULL_REASONS, round_down

from .models import EventOrder, EventOrderDue
from .place_money import place_money

ZERO = Decimal("0")


def has_type_change(registration):
    """A single registration that ever moved between ticket types with money on either side."""
    from .orders_pricing import _refunded_type_changes, _registration_payment

    if EventOrder.objects.filter(source_registration=registration, kind=EventOrder.Kind.TYPE_CHANGE,
                                 status=EventOrder.Status.PAID).exists():
        return True
    payment = _registration_payment(registration)
    return payment is not None and _refunded_type_changes(payment, registration) > 0


def _open(charge, registration, amount, *, seat, kind, reason_code, actor, facts=None):
    from apps.payments.models import Payment
    from apps.payments.services_refund_partial import add_due_share

    from .orders_refunds import open_order_due

    payment = charge.payment
    facts = {key: value for key, value in (facts or {}).items() if key != "share"}
    if (seat is not None and payment.subject_type == Payment.SubjectType.EVENT_ORDER
            and payment.subject_id == seat.order_id):
        # The place's own order: a due names the place, which the order's count reads.
        return open_order_due(seat.order, amount=amount, kind=kind, actor=actor, reason_code=reason_code,
                              seat=seat, snapshot=facts)
    return add_due_share(payment, amount=amount, reason_code=reason_code, actor=actor,
                         snapshot={**facts, "registration_id": registration.pk})


def cheaper_ticket(registration, difference, *, actor):
    """`difference` is between list prices; a charge with tax on top gives its tax back too."""
    seat = getattr(registration, "order_seat", None)
    rest = Decimal(difference)
    opened = []
    for charge in reversed(place_money(registration)):
        room = max(charge.offerable - charge.open, ZERO)
        if rest <= 0 or room <= 0 or charge.paid <= 0:
            continue
        rate = charge.price / charge.paid if charge.price > 0 else Decimal(1)
        amount = round_down(min(rest / rate, room), charge.payment.currency)
        if amount <= 0:
            continue
        rest -= amount * rate
        opened.append(_open(charge, registration, amount, seat=seat, kind=EventOrderDue.Kind.TYPE_CHANGE,
                            reason_code="ticket_type_changed", actor=actor))
    return opened


def _already_given(charge, registration, reason_code):
    return any(share.get("reason_code") == reason_code and share.get("registration_id") == registration.pk
               for case in charge.payment.refund_cases.all()
               for share in (case.policy_snapshot or {}).get("shares", []))


def cancellation_shares(charges, due, fraction):
    """`[(charge, amount)]`, newest change first, so a fee already taken off `due` comes off the oldest.

    `due` is the policy's share of what the place cost, less the fee. What already went back for the
    place, or is recorded as still owed to it, comes off; a declined price drop did not go back and
    lowers nothing (backend-B25-r9 F2)."""
    due = max(due - sum((charge.returned + charge.open for charge in charges), ZERO), ZERO)
    found = []
    for charge in reversed(charges):
        share = round_down(charge.paid * fraction, charge.payment.currency) - charge.returned - charge.open
        amount = min(due, max(share, ZERO), max(charge.left - charge.open, ZERO))
        if amount > 0:
            due -= amount
            found.append((charge, amount))
    return found


@transaction.atomic
def cancelled_place(registration, *, actor, seat=None, reason_code="registration_cancelled"):
    """The policy's share of each charge; the policy fee is taken once."""
    from .orders_refunds import policy_share

    lock_makerspaces((registration.event.makerspace_id,), role="write", serialize=True)
    charges = place_money(registration, seat=seat)
    if not charges:
        return []
    total = sum((charge.paid for charge in charges), ZERO)
    if reason_code in FULL_REASONS:
        due, facts, fraction = total, {"rule": FULL_REASONS[reason_code]}, Decimal(1)
    else:
        order = seat.order if seat is not None else SimpleNamespace(
            event=registration.event, makerspace=registration.event.makerspace,
            currency=charges[0].payment.currency)
        due, facts = policy_share(order, total, cancelled_at=registration.cancelled_at or timezone.now(),
                                  payment=charges[0].payment)
        band = facts.get("band")
        fraction = {"full": Decimal(1), "partial": Decimal(facts.get("partial_percent") or 0) / 100}.get(band, ZERO)
    if seat is None and any(_already_given(charge, registration, reason_code) for charge in charges):
        return []  # a repeat of this cancellation
    opened = []
    for charge, amount in cancellation_shares(charges, due, fraction):
        case = _open(charge, registration, amount, seat=seat, kind=EventOrderDue.Kind.SEAT_CANCELLED,
                     reason_code=reason_code, actor=actor, facts=facts)
        if case is not None:
            opened.append(case)
    return opened
