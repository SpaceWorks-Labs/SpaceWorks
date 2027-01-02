"""Paid tickets for an event not yet held that would cost less now (#163A).

Per registration, from frozen rows only (lane L6's contract,
`events.orders_pricing.paid_ticket_price`): what the seat really cost after its
discounts and any earlier offer, and the ticket's list price when it was sold -- the
order line's `unit_amount`, or the single registration's quoted line. The drop is taken
in proportion to what the seat cost, so a seat bought with a promo code gets the promo's
share of it. A seat that ever changed ticket type is owed what was really paid for it above
the new price, on each charge for the part that charge took (`seat_charges`). Pay-what-you-want tickets and series passes are never re-priced: the member
chose the amount, or one price covers many occasions.
"""

from decimal import Decimal

from django.utils import timezone

from apps.payments.price_drop.preview import note_other_currency
from apps.payments.price_drop.seat_charges import available, seat_charges
from apps.payments.price_drop.shares import Affected, by_unit
from apps.payments.refund_policy import round_down

FIXED = "fixed"


def list_price(registration, payment):
    """The ticket's list price at sale, or None for a seat this finder never re-prices."""
    seat = getattr(registration, "order_seat", None)
    if seat is not None:
        return seat.line.unit_amount if seat.line.kind == "ticket" else None
    lines = (payment.pricing_snapshot or {}).get("lines") or []
    if lines and lines[0].get("unit_amount") not in (None, ""):
        return Decimal(str(lines[0]["unit_amount"]))
    from apps.events.service_payments import registration_amount
    return Decimal(registration_amount(registration) or 0)


def type_changed(registration, payment):
    """Whether the seat is held in another ticket type than the one first charged: that type's
    list price says nothing about what the guest paid for the type they hold now."""
    seat = getattr(registration, "order_seat", None)
    if seat is not None:
        return seat.line.ticket_type_id != registration.ticket_type_id
    lines = (payment.pricing_snapshot or {}).get("lines") or []
    detail = (lines[0].get("detail") or {}) if lines else {}
    return "ticket_type_id" in detail and detail["ticket_type_id"] != registration.ticket_type_id


def find_tickets(event, *, ticket_type=None):
    from apps.events.models import EventRegistration
    from apps.events.quote_currency import space_currency

    if event.starts_at is None or event.starts_at <= timezone.now():
        return []
    if ticket_type is not None and ticket_type.pricing_mode != FIXED:
        return []
    after = Decimal(ticket_type.amount if ticket_type is not None else event.payment_amount or 0)
    rows = EventRegistration.objects.filter(event=event, status=EventRegistration.Status.REGISTERED)
    rows = rows.filter(ticket_type=ticket_type) if ticket_type is not None else rows.filter(ticket_type__isnull=True)
    currency = space_currency(event.makerspace).lower()
    found, used = [], {}
    for registration in rows.select_related("event").order_by("pk"):
        found.extend(_seat(event, registration, after=after, currency=currency, used=used))
    return found


def _seat(event, registration, *, after, currency, used):
    seat = getattr(registration, "order_seat", None)
    if seat is not None and seat.line.kind != "ticket":
        return []
    charges, changed = seat_charges(registration)
    other = [charge for charge in charges if charge.payment.currency.lower() != currency]
    if other:
        note_other_currency(other[0].payment, "registration", registration.pk, event.title,
                            sum(charge.left for charge in other))
    charges = [charge for charge in charges if charge not in other]
    if not charges:
        return []
    first = charges[-1].payment
    paid = sum(charge.paid for charge in charges)
    back = sum(charge.back for charge in charges)
    if changed or type_changed(registration, first):
        # `after` is a list price; a charge with tax on top holds that much more for it.
        price = sum(charge.price for charge in charges)
        held = paid - back
        baseline, owed = held, held - (after * paid / price if price > 0 else after)
    else:
        before = list_price(registration, first)
        if before is None:
            return []
        result = by_unit(first, f"registration:{registration.pk}", before=before, after=after, paid=paid,
                         back=back)
        if result is None:
            return []
        baseline, owed = result
    return _offers(event, registration, charges, baseline=baseline, after=after, owed=owed, used=used)


def _offers(event, registration, charges, *, baseline, after, owed, used):
    """One offer per charge, for the part that charge took; what none can carry is uncovered."""
    def item(payment, amount, uncovered=False):
        return Affected(area="events", item_type="registration", item_id=registration.pk, label=event.title,
                        payment=payment, before=baseline, after=after, difference=amount, uncovered=uncovered,
                        starts_at=event.starts_at, timezone=event.timezone_name,
                        facts={"registration_id": registration.pk})

    found = []
    for charge in charges:
        payment = charge.payment
        part = round_down(max(min(owed, charge.left + charge.unsure), 0), payment.currency)
        if part <= 0:
            continue
        owed -= part
        offer = round_down(max(min(part, charge.left, available(payment) - used.get(payment.pk, 0)), 0), payment.currency)
        if offer > 0:
            used[payment.pk] = used.get(payment.pk, 0) + offer
            found.append(item(payment, offer))
        if part > offer:
            found.append(item(payment, part - offer, uncovered=True))
    return found
