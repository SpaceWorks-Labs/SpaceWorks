"""Shop sales (release 2 L22, #137 "shop reports"): orders, units, sales and refunds by month.

Read for the Shop Manager and the Space Manager (`manage_shop`), never needing view_finance:
every figure is the shop's own money (domain `shop`). Sales are the amounts of orders paid
in the window (by the makerspace-local month they were paid); refunds are the succeeded
refunds of shop charges in the window. A cancelled or unfilled order counts as sold only
if it was paid, and its refund shows when staff approved it. Amounts never mix currencies.
"""

from collections import defaultdict
from decimal import Decimal

from django.db.models.functions import Coalesce

from apps.makerspaces.local_time import to_local
from apps.operations.report_types import ReportResult
from apps.operations.reports_common import apply_range
from apps.operations.reports_finance_sources import finance_window

from apps.payments.constants import money_taken

FIELDS = ("month", "channel", "currency", "orders", "units", "sales", "tax", "refunds", "net")
ZERO = Decimal("0.00")
SOLD = ("paid", "ready", "collected", "refunded", "unfulfilled", "cancelled")


def _spaces(makerspace_id):
    from apps.makerspaces.models import Makerspace
    from apps.operations.report_scope import scoped_ids

    return Makerspace.objects.filter(pk__in=scoped_ids(makerspace_id)).order_by("pk")


def paid_orders(space, bounds):
    from django.db.models import OuterRef, Subquery

    from apps.payments.models import Payment
    from apps.shop.models import ShopOrder

    # The charge's status rides along in the same query, so a waived order is told apart (line-web-04a-r6 F2).
    status = Payment.objects.filter(makerspace_id=OuterRef("makerspace_id"), subject_type=Payment.SubjectType.SHOP_ORDER,
                                    subject_id=OuterRef("pk")).values("status")[:1]
    rows = ShopOrder.objects.filter(makerspace=space, status__in=SOLD, paid_at__isnull=False).annotate(
        report_payment_status=Subquery(status)).prefetch_related("lines").order_by("paid_at", "pk")
    return apply_range(rows, "paid_at", bounds)


def taken(order):
    """Was money taken for this settled order? A waived one still counts as an order and its units as sold, but
    its money is nothing. With no charge row (an order from before the ledger) it was, as these reports read it."""
    status = getattr(order, "report_payment_status", None)
    return status is None or money_taken(status)


def charged(order):
    return order.amount_due if taken(order) else ZERO


def shop_refunds(space, bounds):
    from apps.payments.models import Refund

    # A refund of a separate capture (money that came in on top, e.g. paid twice) gives back money that was never in
    # sales, so it is not a shop refund here; the finance report still shows it (line-web-04a-r7 F2).
    rows = Refund.objects.filter(payment__makerspace=space, payment__subject_type="shop_order",
                                 status=Refund.Status.SUCCEEDED, amended_by__isnull=True,
                                 capture_payment_key="").select_related("payment")
    return apply_range(rows.alias(report_refund_at=Coalesce("settled_at", "created_at")), "report_refund_at", bounds)


def build_shop_sales(makerspace_id, *, limit=None, date_range=None, actor=None):
    records = []
    for space in _spaces(makerspace_id):
        bounds = finance_window(space, date_range)
        groups = defaultdict(lambda: {"orders": 0, "units": 0, "sales": ZERO, "tax": ZERO, "refunds": ZERO})
        for order in paid_orders(space, bounds):
            group = groups[(to_local(space, order.paid_at).strftime("%Y-%m"), order.channel, order.currency)]
            group["orders"] += 1
            group["units"] += sum(line.quantity for line in order.lines.all())
            group["sales"] += charged(order)
            group["tax"] += order.tax_total if taken(order) else ZERO
        for refund in shop_refunds(space, bounds):
            at = refund.settled_at or refund.created_at
            groups[(to_local(space, at).strftime("%Y-%m"), "refund", refund.currency)]["refunds"] += refund.amount
        for (month, channel, currency) in sorted(groups):
            values = groups[(month, channel, currency)]
            records.append({"month": month, "channel": channel, "currency": currency, **values,
                            "net": values["sales"] - values["refunds"]})
    return ReportResult(FIELDS, records if limit is None else records[:limit], {
        "definition": "Shop orders paid in each makerspace-local month, by channel (online or the front desk), "
                      "with the units sold, what was charged and the tax in it; refunds approved through "
                      "refund cases are their own rows.",
        "columns": "sales = amount charged (tax included); net = sales - refunds.",
        "calendar": "makerspace local time",
    })


def shop_summary(space, start=None, end=None):
    """The staff Shop reports view: totals, channels, methods, months and top items."""
    orders, refunds = defaultdict(list), defaultdict(list)
    for order in paid_orders(space, (start, end)):
        orders[order.currency].append(order)
    for refund in shop_refunds(space, (start, end)):
        refunds[refund.currency].append(refund)
    return {"by_currency": [
        _currency_summary(space, currency, orders[currency], refunds[currency])
        for currency in sorted(orders.keys() | refunds.keys())
    ]}


def _currency_summary(space, currency, orders, refunds):
    from apps.payments.models import ManualSettlement

    by_channel, by_month, items = defaultdict(lambda: [0, ZERO]), defaultdict(lambda: [ZERO, ZERO]), {}
    for order in orders:
        by_channel[order.channel][0] += 1
        by_channel[order.channel][1] += charged(order)
        by_month[to_local(space, order.paid_at).strftime("%Y-%m")][0] += charged(order)
        for line in order.lines.all():
            row = items.setdefault(line.label, [0, ZERO])
            row[0] += line.quantity
            row[1] += line.line_total if taken(order) else ZERO
    for refund in refunds:
        by_month[to_local(space, refund.settled_at or refund.created_at).strftime("%Y-%m")][1] += refund.amount
    methods = defaultdict(lambda: ZERO)
    settlements = ManualSettlement.objects.filter(payment__subject_type="shop_order", payment__makerspace=space,
                                                  payment__subject_id__in=[o.pk for o in orders],
                                                  amended_by__isnull=True)
    offline = 0
    for row in settlements:
        methods[row.method] += row.amount
        offline += row.amount
    sales = sum((charged(order) for order in orders), ZERO)
    online = sales - offline
    if online > 0:
        methods["online"] += online
    refunded = sum((refund.amount for refund in refunds), ZERO)
    top = sorted(items.items(), key=lambda pair: (-pair[1][1], pair[0]))[:10]
    return {
        "currency": currency,
        "totals": {"orders": len(orders), "sales": sales, "refunds": refunded, "net": sales - refunded,
                   "tax": sum((order.tax_total for order in orders if taken(order)), ZERO)},
        "by_channel": [{"channel": key, "orders": value[0], "sales": value[1]} for key, value in sorted(by_channel.items())],
        "by_method": [{"method": key, "amount": value} for key, value in sorted(methods.items())],
        "by_month": [{"month": key, "sales": value[0], "refunds": value[1]} for key, value in sorted(by_month.items())],
        "top_items": [{"label": label, "quantity": value[0], "sales": value[1]} for label, value in top],
    }
