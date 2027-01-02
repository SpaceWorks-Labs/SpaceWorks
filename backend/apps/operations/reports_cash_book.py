"""Manual money in/out by method. Effective receipts, actual transfer dates."""

from decimal import Decimal

from apps.operations.report_registry import ReportResult
from apps.makerspaces.models import Makerspace
from apps.operations.report_scope import scoped_ids
from apps.operations.reports_common import apply_range
from apps.operations.reports_finance_sources import finance_window
from apps.payments.unit_payer_scope import payer_user_ids
from apps.payments.models import ManualSettlement, Refund

FIELDS = ("currency", "method", "collected_amount", "refunded_amount", "net_amount")


def build_payment_cash_book(makerspace_id, *, limit=None, date_range=None, actor=None):
    groups = {}
    for space in Makerspace.objects.filter(pk__in=scoped_ids(makerspace_id)).order_by("pk"):
        bounds = finance_window(space, date_range)
        payers = payer_user_ids(actor, space.pk, "view_finance")
        receipts = ManualSettlement.objects.filter(payment__makerspace=space, amended_by__isnull=True)
        refunds = Refund.objects.filter(payment__makerspace=space, provider="manual", amended_by__isnull=True)
        for rows, at, column in ((receipts, "received_at", "collected_amount"),
                                 (refunds, "refunded_at", "refunded_amount")):
            if payers is not None:
                rows = rows.filter(payment__member_id__in=payers)
            for currency, method, amount in apply_range(rows, at, bounds).values_list("currency", "method", "amount").iterator():
                target = groups.setdefault((space.pk, currency, method), {
                    "makerspace_id": space.pk, "currency": currency, "method": method,
                    "collected_amount": Decimal("0.00"), "refunded_amount": Decimal("0.00"),
                })
                target[column] += amount
    records = []
    for key in sorted(groups):
        row = groups[key]
        row["net_amount"] = row["collected_amount"] - row["refunded_amount"]
        if makerspace_id is not None:
            row.pop("makerspace_id")
        records.append(row)
    fields = (("makerspace_id",) + FIELDS) if makerspace_id is None else FIELDS
    return ReportResult(fields, records[:limit] if limit is not None else records)
