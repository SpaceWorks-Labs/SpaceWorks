"""Returns (`shop.returns`, Q-S7): staff take units back and open the refund case for them.

Within the space's returns window (default 14 days from payment; 0 = no returns), staff
choose per line how many units come back and whether each goes back to stock or is
written off; either way a `ShopStockMovement` is written through the availability module.
The money owed is added to the charge's refund case (`add_due_share`) for staff to approve
or decline in the refund queue: nothing is refunded automatically (#59). An order whose
every unit came back is marked `refunded`.
"""

import json
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext

from apps.core.lock_order import lock_related_makerspaces
from apps.audit import services as audit
from apps.payments.money import quantize_money

from .errors import ShopRefused
from .models import ShopOrder, ShopOrderReturn, ShopSettings
from .orders_core import order_payment

RETURNABLE = (ShopOrder.Status.PAID, ShopOrder.Status.READY, ShopOrder.Status.COLLECTED)


def mutation_retry(target, *, actor, key, actions, payload):
    """Read the append-only command receipt while the caller holds the target row lock."""
    key = (key or "").strip()
    if not key:
        return None, {}
    if len(key) > 64:
        from rest_framework.exceptions import ValidationError

        raise ValidationError({"code": "idempotency_key_invalid", "detail": gettext("The Idempotency-Key is too long.")})
    from apps.audit.models import AuditLog

    scope = f"{target._meta.label_lower}:{target.pk}"
    identity = salted_hmac(f"shop-retry-key:{scope}", key, algorithm="sha256").hexdigest()
    digest = salted_hmac("shop-retry-intent", json.dumps([actor.pk, payload], sort_keys=True),
                         algorithm="sha256").hexdigest()
    prior = AuditLog.objects.filter(makerspace_id=target.makerspace_id, target_type=target._meta.label_lower,
                                   target_id=str(target.pk), action__in=actions, meta__retry_key=identity).first()
    if prior is not None and prior.meta["retry_digest"] != digest:
        raise ShopRefused("idempotency_conflict", gettext("That Idempotency-Key was used for a different change."))
    return prior, {"retry_key": identity, "retry_digest": digest}


def with_return_totals(lines):
    return lines.annotate(returned_quantity=Sum("returns__quantity", default=0),
                          returned_amount=Sum("returns__amount", default=0))


def _share(line, quantity, line_amount, already=0, pending_amount=Decimal("0")):
    """The money owed for `quantity` more units of `line`.

    Each unit is rounded DOWN, so the last unit takes whatever is left of the line (flow audit
    FLOW-MONEY): a line returned in instalments used to leave its rounding pennies unrefunded forever.
    """
    if already + quantity == line.quantity:
        return max(Decimal("0"), line_amount - line.returned_amount - pending_amount)
    each = quantize_money(line_amount / Decimal(line.quantity), line.order.currency, rounding=ROUND_DOWN)
    return each * quantity


@transaction.atomic
def record_return(order, *, actor, rows, reason="", idempotency_key=""):
    """`rows`: [{line_id, quantity, disposition}]. Returns the new `ShopOrderReturn` rows."""
    from apps.inventory.availability import return_shop_stock, shop_stock_units
    from apps.payments.services_refund_partial import add_due_share

    order = lock_related_makerspaces(
        ShopOrder.objects.select_related('makerspace')
        .filter(pk=order.pk), role="write",
    ).select_for_update(of=('self',)).get()
    from .gates import write_allowed
    write_allowed(order.makerspace)
    prior, retry_meta = mutation_retry(order, actor=actor, key=idempotency_key, actions=("shop.refund_requested",),
                                       payload={"rows": rows, "reason": reason})
    if prior is not None:
        return list(order.returns.filter(pk__in=prior.meta["return_ids"]).order_by("pk"))
    window = ShopSettings.for_makerspace(order.makerspace).returns_window_days
    if order.status not in RETURNABLE or not order.paid_at:
        raise ShopRefused("return_window_closed", gettext("Only a paid order can take a return."))
    if window <= 0 or timezone.now() > order.paid_at + timedelta(days=window):
        raise ShopRefused("return_window_closed", gettext("The returns window for this order has closed."))
    lines = {line.pk: line for line in with_return_totals(order.lines.select_related("variant__product")).order_by("pk")}
    bundles = bool((order.pricing_snapshot or {}).get("bundles"))
    payment = order_payment(order)
    line_amounts = {line.pk: line.line_total for line in lines.values()}
    if order.amount_due > order.total > 0:
        extra, net_so_far, allocated = order.amount_due - order.total, Decimal("0"), Decimal("0")
        for line in lines.values():
            net_so_far += line.line_total
            tax_through_line = quantize_money(extra * net_so_far / order.total, order.currency, rounding=ROUND_DOWN)
            line_amounts[line.pk] += tax_through_line - allocated
            allocated = tax_through_line
    made, owed, pending, pending_amounts = [], Decimal("0"), {}, {}
    for row in rows or ():
        line, quantity = lines.get(int(row.get("line_id", 0))), int(row.get("quantity") or 0)
        disposition = row.get("disposition") or ShopOrderReturn.Disposition.RESTOCK
        if line is None or quantity < 1 or disposition not in ShopOrderReturn.Disposition.values:
            raise ShopRefused("return_exceeds_sold", gettext("Each return names a line of this order, a quantity and "
                                                     "restock or write-off."))
        already = line.returned_quantity + pending.get(line.pk, 0)
        if already + quantity > line.quantity:
            raise ShopRefused("return_exceeds_sold", gettext("Only %(count)s of %(label)s can still come back.")
                                                     % {"count": line.quantity - already, "label": line.label}, line_id=line.pk)
        pending[line.pk] = pending.get(line.pk, 0) + quantity
        return_shop_stock(order, shop_stock_units(line.variant, quantity, bundles=bundles), actor=actor,
                          write_off=disposition == ShopOrderReturn.Disposition.WRITE_OFF,
                          reason=(reason or "Returned")[:200])
        amount = _share(line, quantity, line_amounts[line.pk], already, pending_amounts.get(line.pk, Decimal("0")))
        pending_amounts[line.pk] = pending_amounts.get(line.pk, Decimal("0")) + amount
        owed += amount
        made.append(ShopOrderReturn(makerspace=order.makerspace, order=order, line=line, quantity=quantity,
                                    disposition=disposition, amount=amount, reason=(reason or "")[:200],
                                    created_by=actor))
    if not made:
        raise ShopRefused("return_exceeds_sold", gettext("Choose at least one item to take back."))
    case = None
    if payment is not None and owed > 0:
        case = add_due_share(payment, amount=owed, reason_code="shop_return", actor=actor,
                             snapshot={"shop_order_id": order.pk})
    for row in made:
        row.refund_case = case
        row.save()
    from .consumable_costs import reverse_return_costs
    reverse_return_costs(order, actor=actor)  # restocked units only; a write-off keeps its cost
    if all(line.returned_quantity + pending.get(line.pk, 0) >= line.quantity for line in lines.values()):
        order.status, order.closed_at, order.close_reason = ShopOrder.Status.REFUNDED, timezone.now(), "returned"
        order.save(update_fields=["status", "closed_at", "close_reason"])
    for row in made:
        if row.disposition == "restock":
            audit.record(actor, "shop.stock_returned", makerspace=order.makerspace, target=order,
                         meta={"order_id": order.pk, "line_id": row.line_id, "variant_id": row.line.variant_id, "quantity": row.quantity})
        else:
            audit.record(actor, "shop.stock_written_off", makerspace=order.makerspace, target=order,
                         meta={"order_id": order.pk, "line_id": row.line_id, "variant_id": row.line.variant_id, "quantity": row.quantity})
    audit.record(actor, "shop.refund_requested", makerspace=order.makerspace, target=order, meta={
        "order_id": order.pk, "case_id": getattr(case, "pk", None), "amount": str(owed), "currency": order.currency,
        "restocked": sum(r.quantity for r in made if r.disposition == "restock"),
        "written_off": sum(r.quantity for r in made if r.disposition == "write_off"),
        **({"return_ids": [row.pk for row in made], **retry_meta} if retry_meta else {})})
    return made
