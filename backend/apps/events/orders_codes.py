"""Access codes and promo codes for orders (release 2 L6, G29).

Codes stay credentials: matched by their deployment-keyed digest, never echoed, and every
invalid, expired, revoked, exhausted or foreign code is the same 404
(`access_code_invalid` for access codes, `promo_code_invalid` for promos: one code for every cause).
A use is spent only when the order is placed, under the promo row lock.
"""

from django.utils.translation import gettext
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.payments.money import quantize_money

from .invites import code_digest
from .models import EventPromoCode
from .orders_errors import OrderRefused


def _live(event, code, *, lock=False):
    rows = EventPromoCode.objects.filter(event=event, makerspace=event.makerspace,
                                         code_digest=code_digest(code, "promo"))
    promo = (rows.select_for_update() if lock else rows).first()
    if promo is None or promo.revoked_at or promo.uses >= promo.max_uses or (
            promo.expires_at and promo.expires_at <= timezone.now()):
        return None
    return promo


def unlocked_types(event, codes, *, lock=False):
    """`(ticket_type_ids, promos)` for the access codes given; any bad code refuses all."""
    ids, promos = set(), {}
    for code in codes or ():
        promo = _live(event, code, lock=lock)
        if promo is None or promo.kind != "access":
            raise OrderRefused("access_code_invalid", gettext("That access code is not valid for this event."))
        ids.add(promo.ticket_type_id)
        promos[promo.pk] = promo
    return ids, list(promos.values())


def discount_promo(event, code, *, lock=False):
    if not code:
        return None
    from .feature_gates import require_feature
    require_feature(event, "events.promo_codes")
    promo = _live(event, code, lock=lock)
    if promo is None or promo.kind != "discount":
        raise NotFound({"detail": gettext("Promo code not found."), "code": "promo_code_invalid"})
    return promo


def _off(promo, amount, currency=None):
    value = amount * Decimal(promo.percent_off) / 100 if promo.percent_off else promo.amount_off
    return quantize_money(min(amount, value), currency, ROUND_HALF_UP)


def apply_promo(promo, ticket_lines, currency=None):
    """Per-line promo discounts `{index: amount}` and the uses spent.

    `ticket_lines` holds `(index, ticket, quantity, net)` for fixed-price ticket lines,
    `net` being the line after the member discount (the promo goes on top, A3). Per
    ticket: every eligible ticket is discounted and spends one use; with too few uses
    left only that many are. Per order: one discount on the eligible net, one use.
    """
    if promo is None:
        return {}, 0
    eligible = [row for row in ticket_lines if promo.ticket_type_id in (None, row[1].pk) and row[3] > 0]
    if not eligible:
        return {}, 0
    if promo.applies_per == "order":
        subtotal = sum((row[3] for row in eligible), Decimal("0"))
        total, discounts = _off(promo, subtotal, currency), {}
        cumulative_net = allocated = Decimal("0")
        for index, _ticket, _quantity, net in eligible:
            cumulative_net += net
            cumulative_discount = quantize_money(total * cumulative_net / subtotal, currency)
            discounts[index] = cumulative_discount - allocated
            allocated = cumulative_discount
        return discounts, 1
    remaining, discounts, used = promo.max_uses - promo.uses, {}, 0
    for index, _ticket, quantity, net in eligible:
        count = min(quantity, remaining - used)
        if count <= 0:
            break
        unit = quantize_money(net / quantity, currency)
        discounts[index] = min(net, _off(promo, unit, currency) * count)
        used += count
    return discounts, used


def spend(promo, uses):
    if promo is None or uses <= 0:
        return
    locked = EventPromoCode.objects.select_for_update().get(pk=promo.pk)
    if locked.uses + uses > locked.max_uses or locked.revoked_at:
        raise NotFound({"detail": gettext("Promo code not found."), "code": "promo_code_invalid"})
    locked.uses += uses
    locked.save(update_fields=["uses"])


def release_order_uses(order, actor):
    """Return the frozen uses exactly once, inside a locked order's terminal transition."""
    from apps.audit.services import record

    from collections import Counter

    uses = {(row["kind"], row["created_at"]): row["uses"] for row in order.pricing_snapshot.get("code_uses", ())}
    if not uses:
        return
    # Creation times survive tenant moves, where the promo's primary key can change.
    rows = list(EventPromoCode.objects.select_for_update().filter(
        makerspace_id=order.makerspace_id, event_id=order.event_id,
        created_at__in={created_at for _, created_at in uses},
    ).order_by("pk"))
    matches = Counter((promo.kind, promo.created_at.isoformat()) for promo in rows)
    returned = 0
    for promo in rows:
        key = promo.kind, promo.created_at.isoformat()
        count = min(promo.uses, uses.get(key, 0)) if matches[key] == 1 else 0
        if count:
            promo.uses -= count
            promo.save(update_fields=["uses"])
            returned += count
    if returned:
        record(actor, "event.order_code_uses_released", makerspace=order.makerspace, target=order,
               meta={"uses": returned})
