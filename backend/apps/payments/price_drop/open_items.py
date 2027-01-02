"""Money a price drop owes that no refund case can carry (decision 2338).

It stays an open item, one per seat and charge, until staff settle it. It is kept in the
append-only audit log: what was recorded, less what was marked settled and what staff have
refunded by hand on that charge since the first record.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.exceptions_refunds import RefundCaseConflict
from apps.payments.models import Payment, Refund

RECORDED = "pricing.price_drop_uncovered"
SETTLED = "pricing.price_drop_uncovered_settled"
ZERO = Decimal("0")


def hand_refunds(payment, since=None):
    """Money staff returned on this charge outside every refund case."""
    rows = Refund.objects.filter(
        payment=payment, status__in=Refund.COUNTED_STATUSES, amended_by__isnull=True, capture_payment_key="",
        refund_cases__isnull=True).exclude(amends__refund_cases__isnull=False)
    if since is not None:
        rows = rows.filter(created_at__gt=since)
    return sum((row.amount for row in rows), ZERO)


def _rows(makerspace_id, **meta):
    return AuditLog.objects.filter(
        makerspace_id=makerspace_id, action__in=(RECORDED, SETTLED), **meta).order_by("created_at", "pk")


def totals(rows):
    """`{(registration_id, payment_id): {recorded, settled, since}}`."""
    found = {}
    for row in rows:
        key = (row.meta.get("registration_id"), row.meta.get("payment_id"))
        item = found.setdefault(key, {"recorded": ZERO, "settled": ZERO, "since": row.created_at})
        item["recorded" if row.action == RECORDED else "settled"] += Decimal(row.meta.get("amount") or 0)
    return found


def for_registration(makerspace_id, registration_id):
    """`{payment_id: item}` for one seat."""
    rows = _rows(makerspace_id, meta__registration_id=registration_id)
    return {payment_id: item for (_, payment_id), item in totals(rows).items()}


def rows_for_registration(makerspace_id, registration_id):
    """`{payment_id: [rows]}` for one place."""
    found = {}
    for row in _rows(makerspace_id, meta__registration_id=registration_id):
        found.setdefault(row.meta.get("payment_id"), []).append(row)
    return found


def record(actor, makerspace, registration_id, payment, amount):
    audit.record(actor, "pricing.price_drop_uncovered", makerspace=makerspace, target=payment, meta={
        "registration_id": registration_id, "payment_id": payment.pk, "amount": str(amount),
        "currency": payment.currency})


@dataclass(frozen=True)
class Standing:
    #: Still to pay back to this person.
    open: Decimal = ZERO
    #: Marked settled and not entered as a refund since (that refund is the same money).
    settled: Decimal = ZERO
    #: Refunded by hand against an item: price-drop money like the other two (decision 2377).
    closed: Decimal = ZERO


def replay(rows, refunds):
    """Which open items the returned money closes, one row at a time (2338, 2349).

    `rows` are this place's open-item rows of one charge, `refunds` the `(when, amount)` refunded by
    hand for the place. A record adds. Settling takes off. A refund takes off at most what is open at
    that moment, so it never eats a later record; after a settlement it is first the same money, up to
    the settled amount. Refund cases, price drops and other lines of an order close nothing."""
    events = [(row.created_at, row.action, Decimal(row.meta.get("amount") or 0)) for row in rows]
    events += [(when, "refund", amount) for when, amount in refunds]
    owed = settled = unmatched = matched = closed = ZERO
    for _when, kind, amount in sorted(events, key=lambda event: event[0]):
        if kind == RECORDED:
            owed += amount
            continue
        if kind == SETTLED:
            settled, unmatched = settled + amount, unmatched + amount
        else:
            same = min(amount, unmatched)
            unmatched, matched, amount = unmatched - same, matched + same, amount - same
            closed += same + min(amount, owed)
        owed -= min(amount, owed)
    return Standing(open=owed, settled=settled - matched, closed=closed)


def place_refunds(payment, seat=None):
    """`(when, amount)` refunded by hand for this place. A charge that paid for one place only needs no
    name; on an order's charge the refund counts for the place it names, and an order of one ticket
    and nothing else also counts a refund that was never tied to anything. `when` is the refund itself: a
    corrected receipt is a new row, not newer money."""
    rows = Refund.objects.filter(
        payment=payment, status__in=Refund.COUNTED_STATUSES, amended_by__isnull=True, capture_payment_key="",
        refund_cases__isnull=True).exclude(amends__refund_cases__isnull=False).order_by("created_at", "pk")
    from apps.events.orders_returned import _chain, named_places, one_place_only

    every = {pk: (amends_id, created_at) for pk, amends_id, created_at in Refund.objects.filter(
        payment=payment).values_list("pk", "amends_id", "created_at")}
    amends = {pk: amends_id for pk, (amends_id, _created_at) in every.items()}
    when = {row.pk: every[_chain(row.pk, amends)[-1]][1] for row in rows}
    if seat is None:
        return [(when[row.pk], row.amount) for row in rows]
    names = named_places(payment)
    alone = one_place_only(seat.order)
    found = []
    for row in rows:
        said = next((names[pk] for pk in _chain(row.pk, amends) if pk in names), None)
        if said is None:
            amount = row.amount if alone else ZERO
        else:
            amount = sum((part for seat_id, part, *_ in said if seat_id == seat.pk), ZERO)
        if amount:
            found.append((when[row.pk], amount))
    return found


def outstanding(payment, rows, seat=None):
    """The `Standing` of one place on one charge; `seat` for the place of an order on the order's charge."""
    return replay(rows, place_refunds(payment, seat))


def _place(registration_id, payment):
    if getattr(payment, "subject_type", None) != Payment.SubjectType.EVENT_ORDER:
        return None
    from apps.events.models import EventOrderSeat

    return EventOrderSeat.objects.select_related("order").filter(
        registration_id=registration_id, order_id=payment.subject_id).first()


def open_items(makerspace_id):
    """Everything still owed, oldest first, never more than the charge still holds beside what waits in its
    refund case. `given_back` and `charged` are set when the charge returned money nobody tied to a
    place, so staff check before they pay more."""
    from apps.payments.refund_case_money import free_to_give

    found = {}
    for row in _rows(makerspace_id):
        found.setdefault((row.meta.get("registration_id"), row.meta.get("payment_id")), []).append(row)
    payments = {row.pk: row for row in Payment.objects.filter(
        makerspace_id=makerspace_id, pk__in=[payment_id for _, payment_id in found])}
    result, room = [], {}
    for (registration_id, payment_id), rows in found.items():
        payment = payments.get(payment_id)
        if payment is None:
            continue
        seat = _place(registration_id, payment)
        room.setdefault(payment_id, free_to_give(payment))
        owed = min(outstanding(payment, rows, seat).open, room[payment_id])
        if owed <= 0:
            continue
        room[payment_id] -= owed
        unnamed = ZERO
        if seat is not None:
            from apps.events.orders_returned import one_place_only, returned
            unnamed = ZERO if one_place_only(seat.order) else returned(seat.order, payment).unknown
        result.append({"registration_id": registration_id, "payment_id": payment_id,
                       "label": payment.subject_label or "", "amount": str(owed),
                       "currency": payment.currency, "since": rows[0].created_at,
                       "given_back": str(unnamed) if unnamed else None, "charged": str(payment.amount)})
    return result


@transaction.atomic
def settle(actor, makerspace, registration_id, payment_id, amount=None):
    """Staff say the money was dealt with; a row is appended, nothing is edited. `amount` is what they
    saw: when it no longer is what is owed, nothing is settled."""
    from apps.core.lock_order import lock_makerspaces

    lock_makerspaces([makerspace.pk], role="write", serialize=True)  # one settle at a time reads what is owed
    item = next((row for row in open_items(makerspace.pk)
                 if (row["registration_id"], row["payment_id"]) == (registration_id, payment_id)), None)
    if item is None:
        raise NotFound(gettext("Open item not found."))
    if amount is not None and Decimal(str(amount)) != Decimal(item["amount"]):
        raise RefundCaseConflict(gettext("This amount changed. Read it again before settling."),
                                 "open_item_changed", amount=item["amount"])
    payment = Payment.objects.get(pk=payment_id)
    audit.record(actor, "pricing.price_drop_uncovered_settled", makerspace=makerspace, target=payment, meta={
                     "registration_id": registration_id, "payment_id": payment_id, "amount": item["amount"],
                     "currency": item["currency"]})
    from .notices import notify_settled
    # One settle removes the item, so a repeat finds nothing and tells nothing.
    notify_settled(payment, timezone.now().isoformat(), item["amount"], item["currency"])
