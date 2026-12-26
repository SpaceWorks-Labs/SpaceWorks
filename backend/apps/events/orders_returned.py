"""Which place of an order the returned money belongs to: the one count of it (decisions 2265 and 2338).

Every way money goes back names its place: a cancelled registration, a place given back and a cheaper
ticket through the `EventOrderDue` of their refund case, a price drop through its share, and a refund
made by hand (or a case that named nobody) through what staff said, kept in the append-only audit log.
The name follows a refund through a corrected receipt, a refusal by the provider and a late success.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

ZERO = Decimal("0")
NAMED = "payment.refund_place_named"


def _amounts():
    return defaultdict(lambda: ZERO)


@dataclass
class Returned:
    #: Paid out, on its way, or waiting for a decision, for each place.
    places: dict = field(default_factory=_amounts)
    #: The part of `places` that lowered a price: the place itself was kept.
    lower: dict = field(default_factory=_amounts)
    #: The part of `places` refunded outside every refund case.
    hand: dict = field(default_factory=_amounts)
    #: The part of `places` that still waits for a decision, and the case it waits in.
    waiting: dict = field(default_factory=_amounts)
    waiting_case: dict = field(default_factory=dict)
    #: The part of `places` a provider has not confirmed yet.
    on_way: dict = field(default_factory=_amounts)
    #: What an approval gave each place, for each case: `{case_id: {seat_id: amount}}`.
    approved: dict = field(default_factory=dict)
    #: Refunds staff said are for no place (an add-on, a gesture).
    no_place: Decimal = ZERO
    #: Refunds nobody tied to a place; only refunds made before 1.0.0 leave any.
    unknown: Decimal = ZERO

    def of(self, seat_id):
        return self.places.get(seat_id, ZERO)

    def lowered(self, seat_id):
        return self.lower.get(seat_id, ZERO)

    def by_hand(self, seat_id):
        return self.hand.get(seat_id, ZERO)


def _chain(refund_id, amends):
    """A refund and every earlier row it corrects."""
    found = []
    while refund_id is not None and refund_id not in found:
        found.append(refund_id)
        refund_id = amends.get(refund_id)
    return found


def one_place_only(order):
    """Money of this order can only be for its one place: it sold one ticket and nothing else."""
    return order.seats.count() == 1 and not order.lines.filter(kind="addon").exists()


def _money(value):
    return Decimal(str(value or 0))


def case_parts(case, *, names, amends, cases, by_registration, seen=()):
    """`[(seat_id, amount, lowered)]`: the places this refund case is about."""
    from apps.payments.price_drop import SOURCES
    from apps.payments.refund_case_dues import case_dues

    from .models import EventOrderDue
    parts = [(due.seat_id, due.amount, due.kind == EventOrderDue.Kind.TYPE_CHANGE)
             for due in case_dues(case, cases) if due.seat_id is not None]
    failed = []
    for share in (case.policy_snapshot or {}).get("shares", []):
        kind, _, number = str(share.get("item") or "").partition(":")
        if share.get("source") in SOURCES and kind == "registration" and number.isdigit():
            seat_id = by_registration.get(int(number))
            if seat_id is not None:
                parts.append((seat_id, _money(share.get("share")), True))
        if str(share.get("refund_id") or "").isdigit():  # a refund the provider took back joined this case
            failed.append(int(share["refund_id"]))
    if not parts and not failed and case.refund_id:
        failed.append(case.refund_id)
    for refund_id in failed:
        parts += refund_parts(refund_id, names=names, amends=amends, cases=cases, by_registration=by_registration,
                              seen=(*seen, case.pk))
    return parts


def refund_parts(refund_id, *, names, amends, cases, by_registration, seen=()):
    chain = _chain(refund_id, amends)
    said = next((names[pk] for pk in chain if pk in names), None)
    if said is not None:
        return [(seat_id, amount, bool(mark and mark[0])) for seat_id, amount, *mark in said]
    return [part for case in cases if case.refund_id in chain and case.pk not in seen
            for part in case_parts(case, names=names, amends=amends, cases=cases, by_registration=by_registration,
                                   seen=seen)]


def _added(before, after):
    return [(seat_id, total - before.get(seat_id, ZERO)) for seat_id, total in after.items()
            if total > before.get(seat_id, ZERO)]


def tally(refunds, cases, names, by_registration, *, without=None):
    """The count itself. `refunds`: every refund of the charge; `without`: a case being decided now."""
    from apps.payments.models import Refund, RefundCase
    amends = {row.pk: row.amends_id for row in refunds}
    corrected = {row.amends_id for row in refunds if row.amends_id}
    known = {"names": names, "amends": amends, "cases": cases, "by_registration": by_registration}
    result = Returned()

    def add(parts, rest, *, hand):
        for seat_id, amount, lowered in parts:
            took = min(amount, rest)
            rest -= took
            if seat_id is None:
                result.no_place += took
                continue
            result.places[seat_id] += took
            if lowered:
                result.lower[seat_id] += took
            if hand:
                result.hand[seat_id] += took
        return rest

    for row in refunds:
        if row.status not in Refund.COUNTED_STATUSES or row.pk in corrected or row.capture_payment_key:
            continue
        chain = _chain(row.pk, amends)
        hand = not any(case.refund_id in chain for case in cases)
        before = dict(result.places)
        result.unknown += add(refund_parts(row.pk, **known), row.amount, hand=hand)
        if row.status == Refund.Status.PENDING:
            for seat_id, more in _added(before, result.places):
                result.on_way[seat_id] += more
    for case in cases:
        if case.status in RefundCase.ACTIVE_STATUSES and case.pk != without:
            before = dict(result.places)
            add(case_parts(case, **known), case.due_amount or ZERO, hand=False)
            for seat_id, more in _added(before, result.places):
                result.waiting[seat_id] += more
                result.waiting_case.setdefault(seat_id, case.pk)
        elif case.status == RefundCase.Status.APPROVED and getattr(case, "approved_amount", None) is not None:
            parts = refund_parts(case.refund_id, **known) if case.refund_id else case_parts(case, **known)
            rest, gave = case.approved_amount, result.approved.setdefault(case.pk, {})
            for seat_id, amount, _lowered in parts:
                took = min(amount, rest)
                rest -= took
                gave[seat_id] = gave.get(seat_id, ZERO) + took
    return result


def _number(value):
    """An id of the audit log; a row carried from another server may name one that did not travel."""
    text = str(value if value is not None else "")
    return int(text) if text.isdigit() else None


def named_places(payment):
    """`{refund_id: [(seat_id or None, amount, lowered), ...]}` as it was kept with the refund."""
    from apps.audit.models import AuditLog
    names = {}
    for meta in AuditLog.objects.filter(
            makerspace_id=payment.makerspace_id, action=NAMED, target_type=payment._meta.label_lower,
            target_id=str(payment.pk)).order_by("created_at", "pk").values_list("meta", flat=True):
        refund_id = _number(meta.get("refund_id"))
        if refund_id is not None:
            names.setdefault(refund_id, []).append(
                (_number(meta.get("seat_id")), _money(meta.get("amount")), meta.get("lowered") is True))
    return names


def returned(order, payment, *, without=None):
    """What went back on this order's charge, place by place."""
    from apps.payments.models import Refund, RefundCase
    refunds = list(Refund.objects.filter(payment=payment).order_by("pk"))
    cases = list(RefundCase.objects.filter(payment=payment, separate_capture=False)
                 .prefetch_related("event_order_dues").order_by("pk"))
    if not refunds and not cases:
        return Returned()
    by_registration = dict(order.seats.filter(registration__isnull=False).values_list("registration_id", "pk"))
    return tally(refunds, cases, named_places(payment), by_registration, without=without)
