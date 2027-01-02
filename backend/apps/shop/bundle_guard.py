"""A kit's bundle shape is frozen for as long as an order that took its parts can still move stock.

Settlement, a return and an uncollected cancellation all re-expand a bundle line through the kit's CURRENT parts
(`shop_stock_units`), while the hold and the sale used the parts it had at checkout. Editing the parts, or turning
bundle mode off, in between would restock units that were never sold and leave the real ones out (flow audit
FLOW-MONEY). Refused as a typed 409 until those orders are closed.
"""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext

from .errors import ShopRefused
from .models import ShopOrder, ShopOrderLine, ShopSettings

BUNDLE_HOLD_ORDER_STATUSES = (ShopOrder.Status.HELD, ShopOrder.Status.AWAITING_PAYMENT, ShopOrder.Status.PAID, ShopOrder.Status.READY)


def _shape_changes(product, values, components):
    if "bundle_mode" in values and bool(values["bundle_mode"]) != bool(product.bundle_mode):
        return True
    if components is None:
        return False
    wanted = sorted((int(row["variant_id"]), max(int(row.get("quantity") or 1), 1)) for row in components or [])
    return wanted != sorted((part.component_id, part.quantity) for part in product.components.all())


def require_bundle_shape_free(space, product, values, components):
    if not _shape_changes(product, values, components):
        return
    window = ShopSettings.for_makerspace(space).returns_window_days
    returnable = Q(order__status=ShopOrder.Status.COLLECTED, order__paid_at__gte=timezone.now() - timedelta(days=window)) \
        if window > 0 else Q(pk__in=[])
    busy = ShopOrderLine.objects.filter(variant__product=product, order__pricing_snapshot__bundles=True).filter(
        Q(order__status__in=BUNDLE_HOLD_ORDER_STATUSES) | returnable).values("order_id").distinct().count()
    if busy:
        raise ShopRefused("bundle_in_use", gettext("Orders that took this kit's parts are still open or returnable. "
                                                   "Change its parts or bundle mode once they are closed."), orders=busy)
