"""Series-pass money, attributed to the occurrences the pass covers (persona-events F4).

A pass order names a series, not one event, so its ledger rows carry no `event_id`. The pass's amount is
split evenly over `EventOrder.pricing_snapshot["occurrences"]` in minor units, the remainder going to the
first occurrence, so the shares always add back to the original amount. Every lookup is filtered by the
space's own `makerspace`; a pass of another space never attributes anywhere.

A refund is different: when one occurrence is cancelled, `orders_refunds.pass_occurrence_cancelled` opens an
`EventOrderDue` naming THAT occurrence on the refund case. A refund the case paid out therefore goes to the
occurrences its dues name (in proportion to the due amounts when one case holds several); only what is left
over is split evenly (`allocate`). The event revenue report and the per-event finance rows use the same rule.
"""

from dataclasses import replace
from decimal import Decimal

from .money import minor_unit_exponent


def split_evenly(amount, currency, count):
    """`count` shares of `amount` in minor units; the remainder goes to the first share."""
    if count <= 0:
        return []
    exponent = minor_unit_exponent(currency)
    minor = int(Decimal(amount).scaleb(exponent))
    base, remainder = divmod(abs(minor), count)
    sign = -1 if minor < 0 else 1
    return [Decimal(sign * (base + (remainder if index == 0 else 0))).scaleb(-exponent) for index in range(count)]


def split_by_weights(amount, currency, weights):
    """Shares of `amount` proportional to `weights`, in minor units; the remainder goes to the first share."""
    exponent = minor_unit_exponent(currency)
    units = [max(int(Decimal(weight).scaleb(exponent)), 0) for weight in weights]
    total = sum(units)
    if total <= 0:
        return []
    minor = int(Decimal(amount).scaleb(exponent))
    sign = -1 if minor < 0 else 1
    shares = [abs(minor) * unit // total for unit in units]
    shares[0] += abs(minor) - sum(shares)
    return [Decimal(sign * share).scaleb(-exponent) for share in shares]


def allocate(amount, currency, occurrences, pinned=()):
    """`[(event_id, share), ...]` for one pass row, zero shares left out.

    `pinned` is `[(event_id, due_amount), ...]`: the dues the row's refund case settled. They take up to their
    total, in proportion; the rest is split evenly over `occurrences` (remainder on the first). With no
    occurrences everything goes to the pinned events.
    """
    amount = Decimal(amount)
    sign = Decimal(-1) if amount < 0 else Decimal(1)
    pinned = [(event_id, Decimal(due)) for event_id, due in pinned if Decimal(due) > 0]
    due_total = sum((due for _event_id, due in pinned), Decimal(0))
    covered = min(abs(amount), due_total) if occurrences else (abs(amount) if pinned else Decimal(0))
    shares = {}
    for (event_id, _due), share in zip(pinned, split_by_weights(covered, currency, [due for _e, due in pinned])):
        shares[event_id] = shares.get(event_id, Decimal(0)) + share
    for event_id, share in zip(occurrences, split_evenly(abs(amount) - covered, currency, len(occurrences))):
        shares[event_id] = shares.get(event_id, Decimal(0)) + share
    return [(event_id, sign * share) for event_id, share in shares.items() if share]


def pass_occurrences(space, order_ids):
    """`{order_id: [event_id, ...]}` for this space's pass orders, in snapshot order."""
    from apps.events.models import Event, EventOrder

    orders = list(EventOrder.objects.filter(makerspace=space, kind=EventOrder.Kind.PASS, pk__in=set(order_ids))
                  .values_list("pk", "pricing_snapshot"))
    wanted = {pk: [int(e) for e in (snapshot or {}).get("occurrences") or []] for pk, snapshot in orders}
    own = set(Event.objects.filter(makerspace=space, pk__in={e for ids in wanted.values() for e in ids})
              .values_list("pk", flat=True))
    return {pk: [e for e in ids if e in own] for pk, ids in wanted.items()}


def pinned_refunds(space, refund_ids=None):
    """`{refund_id: [(event_id, due_amount), ...]}`: this space's pass dues that name one occurrence, per refund."""
    from apps.events.models import EventOrder, EventOrderDue
    from apps.payments.models import Payment, RefundCase

    from .refund_case_dues import case_dues

    cases = RefundCase.objects.filter(
        payment__makerspace=space, payment__subject_type=Payment.SubjectType.EVENT_ORDER, refund__isnull=False)
    if refund_ids is not None:
        cases = cases.filter(refund_id__in=set(refund_ids))
    cases = list(cases.prefetch_related("event_order_dues"))
    refund_of = {due.pk: case.refund_id for case in cases for due in case_dues(case, cases)}
    rows = EventOrderDue.objects.filter(
        pk__in=refund_of, makerspace=space, order__makerspace=space, order__kind=EventOrder.Kind.PASS,
        event__makerspace=space)
    pinned = {}
    for due_id, event_id, amount in rows.order_by("pk").values_list("pk", "event_id", "amount"):
        pinned.setdefault(refund_of[due_id], []).append((event_id, amount))
    return pinned


def refund_id_of(row):
    """The `Refund` pk of a finance `MoneyRow` (`row_id` "refund:<pk>"), else None."""
    kind, _, pk = (row.row_id or "").partition(":")
    return int(pk) if kind == "refund" and pk.isdigit() else None


def attribute_pass_rows(space, rows):
    """Pass `MoneyRow`s through, replacing each event-less pass-order row by one row per covered occurrence."""
    rows = list(rows)
    candidates = [row.subject_id for row in rows
                  if row.subject_type == "event_order" and row.event_id is None and row.subject_id is not None]
    occurrences = pass_occurrences(space, candidates) if candidates else {}
    refunds = [refund_id_of(row) for row in rows if row.subject_id in occurrences and refund_id_of(row)]
    pinned = pinned_refunds(space, refunds) if refunds else {}
    for row in rows:
        events = occurrences.get(row.subject_id) if row.event_id is None and row.subject_type == "event_order" else None
        held = pinned.get(refund_id_of(row), ()) if events is not None else ()
        if not events and not held:
            yield row
            continue
        for event_id, share in allocate(row.amount, row.currency, events, held):
            yield replace(row, event_id=event_id, amount=share)
