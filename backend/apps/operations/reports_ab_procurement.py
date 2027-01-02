"""Procurement cohorts, spend by kind/item, and receipt lead-time histogram."""

from django.utils.translation import gettext

from apps.operations.reports_ab_common import dated, histogram, hours, result, spaces
from apps.procurement.models import ToBuyItem
from apps.procurement.reports import with_purchase_totals


FIELDS = ("period", "kind", "status", "item_id", "item_name", "lead_time_bucket", "currency", "items", "units",
          "estimated_total", "actual_total", "received_items", "inventoried_items", "order_hours",
          "order_samples", "receive_hours", "receive_samples", "average_order_hours", "average_receive_hours", "last_activity_at")


def build_procurement_performance(makerspace_id, *, limit=None, date_range=None, grain="day", actor=None):
    from apps.accounts import rbac
    from apps.machines import role_scope
    from apps.makerspaces.platform import module_enabled
    from django.db.models import Q
    records = []
    from apps.makerspaces.platform import feature_enabled
    for space in spaces(makerspace_id, "inventory.tobuy|machines.tobuy"):
        # Each stream follows its own parent's To-Buy switch (#97, C-9).
        allowed = Q(kind="hardware") if feature_enabled(space, "inventory.tobuy") else Q(pk__in=[])
        if (actor is not None and feature_enabled(space, "machines.tobuy") and module_enabled(space, "machine_service")
                and rbac.can(actor, rbac.Action.MANAGE_MACHINES, space.pk)):
            scope = role_scope.manage_scope_for(actor, space.pk)
            allowed |= Q(kind="printing") & role_scope.scope_q_for(scope, type_id_paths=("machine_type_id",))
        qs = dated(ToBuyItem.objects.filter(allowed, makerspace=space), "created_at", space, date_range, grain)
        for item in with_purchase_totals(qs).iterator():
            order = hours(item.created_at, item.ordered_at) if item.ordered_at else None
            lead = hours(item.ordered_at, item.received_at) if item.ordered_at and item.received_at else None
            dimensions = dict(makerspace_id=space.pk, period=item.report_period.date(), kind=item.kind,
                              status=item.status, item_id=item.pk, item_name=item.name,
                              lead_time_bucket=histogram(lead) if lead is not None else "unknown",
                              last_activity_at=item.updated_at)
            currency = item.actual_line_currency if item.actual_line is not None else item.estimated_currency
            split_estimate = item.estimated_line is not None and item.estimated_currency != currency
            records.append(dict(
                **dimensions, currency=currency or "unknown", items=1, units=item.quantity,
                estimated_total=None if split_estimate else item.estimated_line, actual_total=item.actual_line,
                received_items=int(item.received_at is not None),
                inventoried_items=int(item.moved_to_inventory_at is not None),
                order_hours=order or 0, order_samples=int(order is not None),
                receive_hours=lead or 0, receive_samples=int(lead is not None),
                average_order_hours=round(order, 2) if order is not None else None,
                average_receive_hours=round(lead, 2) if lead is not None else None,
            ))
            if split_estimate:
                # The estimate has its own currency. Count the item and its lead times once.
                records.append(dict(
                    **dimensions, currency=item.estimated_currency or "unknown", items=0, units=0,
                    estimated_total=item.estimated_line, received_items=0, inventoried_items=0,
                    order_hours=0, order_samples=0, receive_hours=0, receive_samples=0,
                ))
    records.sort(key=lambda row: (row["period"], -row["units"], row["item_name"]))
    return result(FIELDS, records, makerspace_id, limit, meta={"limitations": gettext(
        "Estimates in a different currency have a separate row. Amounts with unknown currency stay per purchase. "
        "Printing rows require machine authority."
    )})
