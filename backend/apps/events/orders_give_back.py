"""Giving money for one place back over every charge that took it (backend-B14-r6 F1).

The first ticket's charge holds the place's own part; each paid ticket-type change holds its
difference, on the charge of the person who paid it (`place_money`). A cheaper ticket and a
cancellation give back newest change first, one refund case per charge, never more than that
charge still holds for this place. Nothing here moves money: staff approve every case.
"""

from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.payments.refund_policy import FULL_REASONS, assess, round_down

from .models import EventOrderDue
from .place_money import place_money
from .registration_decision_money import who_ended

ZERO = Decimal("0")


def _open(charge, registration, amount, *, seat, kind, reason_code, actor, facts=None, take_over=False):
    from apps.payments.models import Payment
    from apps.payments.services_refund_partial import add_due_share

    from .orders_refunds import open_order_due

    payment = charge.payment
    facts = {key: value for key, value in (facts or {}).items() if key != "share"}
    if charge.unknown > 0:  # whoever decides sees that part of the money has no place
        facts["unplaced"] = str(charge.unknown)
    if (seat is not None and payment.subject_type == Payment.SubjectType.EVENT_ORDER
            and payment.subject_id == seat.order_id):
        # The place's own order: a due names the place, which the order's count reads.
        return open_order_due(seat.order, amount=amount, kind=kind, actor=actor, reason_code=reason_code,
                              seat=seat, snapshot=facts)
    return add_due_share(payment, amount=amount, reason_code=reason_code, actor=actor, take_over=take_over,
                         snapshot={**facts, "registration_id": registration.pk})


def cheaper_ticket(registration, difference, *, actor):
    """`difference` is between list prices; a charge with tax on top gives its tax back too."""
    from apps.payments.price_drop import open_items

    seat = getattr(registration, "order_seat", None)
    rest = Decimal(difference)
    opened = []
    for charge in reversed(place_money(registration)):
        # What a refund without a place may have paid already is no case, but an open item staff check.
        sure = max(charge.offerable - charge.open, ZERO)
        room = sure + charge.unsure
        if rest <= 0 or room <= 0 or charge.paid <= 0:
            continue
        rate = charge.price / charge.paid if charge.price > 0 else Decimal(1)
        amount = round_down(min(rest / rate, room), charge.payment.currency)
        if amount <= 0:
            continue
        rest -= amount * rate
        unsure = max(amount - sure, ZERO)
        if unsure > 0:
            open_items.record(actor, registration.event.makerspace, registration.pk, charge.payment, unsure)
            amount -= unsure
        if amount <= 0:
            continue
        opened.append(_open(charge, registration, amount, seat=seat, kind=EventOrderDue.Kind.TYPE_CHANGE,
                            reason_code="ticket_type_changed", actor=actor))
    return opened


def _accepted_again(registration, case):
    """Staff declined this case and then accepted the person again, so it answers an end that no longer stands."""
    from apps.audit.models import AuditLog

    return case.status == "declined" and case.decided_at is not None and AuditLog.objects.filter(
        makerspace_id=registration.event.makerspace_id, action="event.registration_reaccepted",
        meta__registration_id=registration.pk, created_at__gt=case.decided_at).exists()


def _cancelled_before(charge, registration, reason_code):
    """This cancellation was already offered on this charge. A price drop or a cheaper ticket also opens
    a due case, but it only lowered the price, so the rest stays owed (backend-B14-r7 F1)."""
    ended = {"registration_cancelled", "staff_cancelled"}  # one end of a place, under either name
    reasons = ended if reason_code in ended else {reason_code}
    for case in charge.payment.refund_cases.all():
        if case.separate_capture or case.status == "void":  # reversed, or nothing was left
            continue
        if case.reason_code in reasons or any(
                share.get("reason_code") in reasons and share.get("registration_id") in (None, registration.pk)
                for share in (case.policy_snapshot or {}).get("shares", [])):
            if _accepted_again(registration, case):
                continue
            return True
    return False


def _whole_charge(charges):
    """One registration charge that nothing touched yet: `open_due_case` assesses it as a whole."""
    from apps.payments.models import Payment, RefundCase

    if len(charges) != 1 or charges[0].lowered:
        return False
    payment = charges[0].payment
    return payment.subject_type == Payment.SubjectType.EVENT_REGISTRATION and not any(
        case.kind == RefundCase.Kind.DUE and not case.separate_capture for case in payment.refund_cases.all())


def cancellation_shares(charges, due, fraction):
    """`[(charge, amount)]`, newest change first, so a fee already taken off `due` comes off the oldest.

    Decision 2377: `due` is the policy's share of the cost, less the fee, and the cost is what was paid
    less every price drop and cheaper ticket. Every other refund comes off after the percentage. A
    declined price drop did not go back and lowers nothing (backend-B25-r9 F2)."""
    due = max(due - sum((charge.given for charge in charges), ZERO), ZERO)
    found = []
    for charge in reversed(charges):
        share = round_down(charge.cost * fraction, charge.payment.currency) - charge.given
        amount = min(due, max(share, ZERO), max(charge.left - charge.open, ZERO))
        if amount > 0:
            due -= amount
            found.append((charge, amount))
    return found


def still_owed(registration, *, seat=None, reason_code="registration_cancelled", charges=None):
    """`(shares, facts)`: what is still to give back for a cancelled place, and why. Reads only.

    The one answer for the cancellation itself and for the sweep that repairs a missed one. `facts` is
    None when the only charge was never touched: then the policy assesses that charge as a whole."""
    from .orders_refunds import policy_share

    charges = place_money(registration, seat=seat) if charges is None else charges
    full = reason_code in FULL_REASONS
    ended_by = None if full else who_ended(registration)
    if seat is None:
        asked = [_cancelled_before(charge, registration, reason_code) for charge in charges]
        if any(asked) and not full:
            return [], {}  # a repeat of this cancellation
        # A cancelled event also takes the change orders itself; what it took is not asked again.
        charges = [charge for charge, before in zip(charges, asked) if not before]
        if _whole_charge(charges):
            due, _facts = assess(charges[0].payment, reason_code=reason_code,
                                 cancelled_at=None if full else registration.cancelled_at, ended_by=ended_by)
            return ([(charges[0], due)] if due > 0 else []), None
    if not charges:
        return [], {}
    cost = sum((charge.cost for charge in charges), ZERO)
    if full or ended_by == "event":  # a programme ends each place itself when its event is cancelled
        rule = FULL_REASONS[reason_code if full else "event_cancelled"]
        return cancellation_shares(charges, cost, Decimal(1)), {"rule": rule}
    order = seat.order if seat is not None else SimpleNamespace(
        event=registration.event, makerspace=registration.event.makerspace, currency=charges[0].payment.currency)
    due, facts = policy_share(order, cost, cancelled_at=registration.cancelled_at or timezone.now(),
                              payment=charges[0].payment, ended_by=ended_by)
    fraction = {"full": Decimal(1), "partial": Decimal(facts.get("partial_percent") or 0) / 100}.get(
        facts.get("band"), ZERO)
    return cancellation_shares(charges, due, fraction), facts


@transaction.atomic
def cancelled_place(registration, *, actor, seat=None, reason_code="registration_cancelled"):
    """Open the refund cases a cancelled place is owed. Doing it twice opens nothing more."""
    from apps.payments.services_refund_cases import open_due_case

    lock_makerspaces((registration.event.makerspace_id,), role="write", serialize=True)
    shares, facts = still_owed(registration, seat=seat, reason_code=reason_code)
    opened = []
    for charge, amount in shares:
        if facts is None:
            case = open_due_case(charge.payment, reason_code=reason_code, actor=actor,
                                 cancelled_at=registration.cancelled_at, ended_by=who_ended(registration))
        else:
            case = _open(charge, registration, amount, seat=seat, kind=EventOrderDue.Kind.SEAT_CANCELLED,
                         reason_code=reason_code, actor=actor, facts=facts, take_over=True)
        if case is not None:
            opened.append(case)
    if not opened and facts and (covered := _covered_without_a_place(registration, seat, reason_code)):
        from apps.payments.refund_step_notice import not_offered
        not_offered(covered, actor=actor)
    return opened


def _covered_without_a_place(registration, seat, reason_code):
    """The charge on which refunds nobody tied to a place cover what this place would be owed."""
    charges = place_money(registration, seat=seat)
    taken = next((charge.payment for charge in charges if charge.taken > 0), None)
    if taken is None:
        return None
    without = still_owed(registration, seat=seat, reason_code=reason_code,
                         charges=[replace(charge, taken=ZERO) for charge in charges])
    return taken if without[0] else None
