from django.db.models import (
    Avg, Case, CharField, Count, DurationField, ExpressionWrapper, F, Max, OuterRef, Q, Subquery, Sum, When,
)
from django.db.models.functions import Cast, Coalesce
from apps.makerspaces.models import Makerspace
from apps.operations.report_scope import scoped_ids
from apps.operations.report_sources import source_q
from apps.operations.report_types import ReportResult
from apps.operations.reports_common import apply_range, limited, period_expression
from apps.procurement.models import ToBuyItem
from apps.procurement.services_bought import purchase_entries


FIELDS = (
    "period", "kind", "status", "items", "units", "estimated_total", "estimated_currency", "actual_total", "actual_currency",
    "received_items", "inventoried_items", "average_order_hours", "average_receive_hours",
    "last_activity_at",
)


def with_purchase_totals(queryset):
    """Pair the exact ledger amount with its currency, falling back to manual costs."""
    expense = purchase_entries().filter(makerspace_id=OuterRef("makerspace_id"),
                                        source_id=Cast(OuterRef("pk"), CharField()))
    return queryset.annotate(
        estimated_line=F("estimated_unit_cost") * F("quantity"),
        actual_line=Coalesce(Subquery(expense.values("amount")[:1]), F("actual_unit_cost") * F("quantity"),
                             output_field=ToBuyItem._meta.get_field("actual_unit_cost")),
        actual_line_currency=Coalesce(Subquery(expense.values("currency")[:1]), F("actual_currency")),
    )


def build_procurement_performance(makerspace_id, *, limit=None, date_range=None, grain="day"):
    aggregate = makerspace_id is None
    group = ["period", "kind", "status", "estimated_currency", "actual_line_currency", "unknown_currency_item"]
    if aggregate:
        group.insert(0, "makerspace_id")
    items = apply_range(ToBuyItem.objects.filter(
        (Q(kind=ToBuyItem.Kind.HARDWARE) & source_q("inventory.tobuy", "makerspace__"))
        | (Q(kind=ToBuyItem.Kind.PRINTING) & source_q("machines.tobuy", "makerspace__")),
        makerspace_id__in=scoped_ids(makerspace_id, "inventory.tobuy|machines.tobuy")
    ), "created_at", date_range)
    qs = with_purchase_totals(items).annotate(
        period=period_expression("created_at", grain,
                                 makerspace=None if aggregate else Makerspace.objects.get(pk=makerspace_id)),
        # Keep any historical cost with unknown currency on its own row.
        unknown_currency_item=Case(
            When(Q(estimated_unit_cost__isnull=False, estimated_currency="") |
                 Q(actual_line__isnull=False, actual_line_currency=""), then=F("pk")),
        ),
        order_duration=ExpressionWrapper(F("ordered_at") - F("created_at"), output_field=DurationField()),
        receive_duration=ExpressionWrapper(F("received_at") - F("ordered_at"), output_field=DurationField()),
    ).values(*group).annotate(
        items=Count("id"), units=Sum("quantity"), estimated_total=Sum("estimated_line", filter=~Q(estimated_currency="")),
        actual_total=Sum("actual_line", filter=~Q(actual_line_currency="")),
        received_items=Count("id", filter=Q(received_at__isnull=False)),
        inventoried_items=Count("id", filter=Q(moved_to_inventory_at__isnull=False)),
        average_order=Avg("order_duration"), average_receive=Avg("receive_duration"),
        last_activity_at=Max("updated_at"),
    ).order_by(*group)
    records = []
    for row in qs[:limit] if limit is not None and limit >= 0 else qs:
        row.pop("unknown_currency_item")
        row["actual_currency"] = row.pop("actual_line_currency")
        row["average_order_hours"] = _hours(row.pop("average_order"))
        row["average_receive_hours"] = _hours(row.pop("average_receive"))
        records.append(row)
    fields = (("makerspace_id",) + FIELDS) if aggregate else FIELDS
    return ReportResult(fields, limited(records, limit))


def _hours(value):
    return round(value.total_seconds() / 3600, 2) if value is not None else None
