"""The consumable cost of shop sales that draw on an inventory consumable (decision 216 item 11).

A variant linked to an inventory consumable (`shop.consumable_link`) sells that item's own
units, so each sale is also consumption of a priced consumable. The identity is the
`ShopStockMovement` the availability module wrote for it (one per order and stock variant,
bundle parts included), so the existing unique (makerspace, source_kind, source_id) key makes
every record exactly-once and a replayed settlement records nothing new.

* `shop_sale` -- written in the sale's own transaction through `machines.consumable_costs`,
  freezing the item's price at sale time. Only with the `shop` module AND
  `inventory.consumables` on; an unpriced item stays cost-unknown. It never blocks a sale.
* `shop_return` -- a restock (a recorded return or an uncollected cancellation) reverses the
  sale's cost for the units that came back, at the SALE's frozen price, never today's. It
  follows the sale record, not the switches: a recorded cost is corrected even if the
  capability went off since. A write-off moves no units back and keeps the cost.
"""

import logging
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Subquery
from django.db.models.functions import Cast
from django.utils import timezone

from apps.audit.services import record
from apps.makerspaces.platform import feature_enabled, module_enabled

from .models import ShopStockMovement

logger = logging.getLogger(__name__)
SALE, RETURN = "shop_sale", "shop_return"


def costing_enabled(space):
    return module_enabled(space, "shop") and feature_enabled(space, "inventory.consumables")


def _linked(order, kind):
    return list(ShopStockMovement.objects.filter(
        makerspace_id=order.makerspace_id, order_id=order.pk, kind=kind, variant__linked_product__isnull=False,
        variant__makerspace_id=order.makerspace_id).select_related("variant").order_by("pk"))


def record_sale_costs(order, *, actor):
    """Price every linked sale movement of `order` once. Call right after `sell_shop_stock`."""
    if not costing_enabled(order.makerspace):
        return []
    from apps.inventory.models import InventoryProduct
    made = []
    for movement in _linked(order, ShopStockMovement.Kind.SALE):
        product = InventoryProduct.objects.filter(pk=movement.variant.linked_product_id,
                                                  makerspace_id=order.makerspace_id).first()
        if product is None or product.unit_cost is None or movement.quantity >= 0:
            continue
        snapshot = {"unit_cost": str(product.unit_cost), "cost_currency": product.cost_currency,
                    "cost_unit": product.cost_unit}
        row = _record_sale_cost(movement, snapshot, actor=actor)
        if row is not None:
            made.append(row)
    return made


def _record_sale_cost(movement, snapshot, *, actor):
    from apps.machines.consumable_costs import record_cost

    source = SimpleNamespace(**{**snapshot, "unit_cost": Decimal(snapshot["unit_cost"]),
                                "makerspace_id": movement.makerspace_id})
    try:
        with transaction.atomic():
            return record_cost(makerspace=movement.makerspace, source_kind=SALE, source_id=movement.pk,
                               quantity=-movement.quantity, measurement_unit="count", price_source=source, actor=actor)
    except Exception as exc:
        record(actor, "shop.sale_cost_failed", makerspace=movement.makerspace, target=movement,
               meta={"price": snapshot, "failure_type": type(exc).__name__})
        logger.warning("shop_sale_cost_unrecorded", extra={"movement_id": movement.pk})
        return None


def sweep_sale_costs(*, limit):
    from apps.audit.models import AuditLog
    from apps.machines.models_tracking import ConsumableCostRecord
    from apps.makerspaces.servability import servable_queryset
    from apps.operations.cloud_jobs import bounded
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    costs = ConsumableCostRecord.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), source_kind=SALE, source_id=OuterRef("pk"),
    )
    failures = AuditLog.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), action="shop.sale_cost_failed",
        target_type=ShopStockMovement._meta.label_lower, target_id=Cast(OuterRef("pk"), CharField()),
    ).order_by("-created_at", "-pk")
    moves = servable_queryset(ShopStockMovement.objects.all(), relation="makerspace").filter(
        kind=ShopStockMovement.Kind.SALE, order__isnull=False).filter(
        Exists(failures),
    ).exclude(Exists(costs)).exclude(Exists(failures.filter(
        created_at__gt=timezone.now() - timedelta(minutes=15),
    ))).annotate(snapshot=Subquery(failures.values("meta")[:1])).select_related("makerspace").order_by("pk")
    # The limit counts sales worked on: those of a space that refuses the write stay, and must not end the run.
    worked, closed = 0, set()
    for move in bounded.page(moves, "shop-sale-costs"):
        if worked >= limit:
            break
        if move.makerspace_id in closed:
            continue
        closed.add(move.makerspace_id)  # until its gate lets this run in
        with (keep_going("shop_sale_cost_recovery", movement_id=move.pk),
              fanout_tenant_write(move.makerspace_id, operation="shop_sale_cost_recovery", counts={}) as allowed):
            if allowed:
                closed.discard(move.makerspace_id)
                from .models import ShopOrder

                with transaction.atomic():
                    from apps.core.lock_order import lock_makerspaces
                    lock_makerspaces((move.makerspace_id,), role="write")
                    order = ShopOrder.objects.select_for_update().filter(pk=move.order_id, makerspace_id=move.makerspace_id).first()
                    if order is not None and _record_sale_cost(move, move.snapshot["price"], actor=None) is not None:
                        reverse_return_costs(order, actor=None)
                worked += 1


def reverse_return_costs(order, *, actor):
    """Reverse, once each, the sale cost of every linked unit `order` put back on the shelf."""
    from apps.machines.models_tracking import ConsumableCostRecord

    returns = _linked(order, ShopStockMovement.Kind.RETURNED)
    if not returns:
        return []
    sales = {m.variant_id: m.pk for m in _linked(order, ShopStockMovement.Kind.SALE)}
    records = ConsumableCostRecord.objects.filter(makerspace_id=order.makerspace_id, source_kind__in=(SALE, RETURN),
                                                  source_id__in=[*sales.values(), *(m.pk for m in returns)])
    by_key = {(row.source_kind, row.source_id): row for row in records}
    made = []
    for movement in returns:
        sale = by_key.get((SALE, sales.get(movement.variant_id)))
        if sale is None or (RETURN, movement.pk) in by_key or movement.quantity <= 0:
            continue
        prior = [by_key[(RETURN, m.pk)] for m in returns
                 if m.variant_id == movement.variant_id and (RETURN, m.pk) in by_key]
        units = min(Decimal(movement.quantity), sale.quantity - sum(r.quantity for r in prior))
        left = sale.cost_total_minor - sum(r.cost_total_minor for r in prior)
        if units <= 0:
            continue
        total = left if units == sale.quantity - sum(r.quantity for r in prior) else min(left, int(
            (units * sale.unit_price_minor_per_measurement_unit).quantize(Decimal(1), rounding=ROUND_HALF_UP)))
        row, created = ConsumableCostRecord.objects.get_or_create(
            makerspace_id=order.makerspace_id, source_kind=RETURN, source_id=movement.pk,
            defaults={"quantity": units, "measurement_unit": sale.measurement_unit, "currency": sale.currency,
                      "unit_price_minor_per_measurement_unit": sale.unit_price_minor_per_measurement_unit,
                      "cost_total_minor": max(total, 0)})
        if created:
            record(actor, "consumable.cost_recorded", makerspace=order.makerspace, target=row,
                   meta={"source_kind": RETURN, "source_id": movement.pk})
            made.append(row)
        by_key[(RETURN, movement.pk)] = row
    return made
