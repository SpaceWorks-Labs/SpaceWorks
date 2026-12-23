"""Maintenance activity by performed calendar period, with schedule snapshots."""

from collections import defaultdict
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import Count
from django.utils import timezone

from apps.maintenance.meters import calendar_due_q
from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
from .reports_common import apply_range, period_expression
from .reports_machine_common import machines, result, spaces
from .reports_maintenance import with_cost_currency

FIELDS = (
    "period", "machine_id", "machine_name", "machine_type", "is_active", "log_count",
    "costed_log_count", "total_cost", "average_cost", "last_performed_at",
    "average_interval_days", "active_schedules", "overdue_schedules", "currency",
)


def _technician_spaces(makerspace_id, actor):
    """Decision 248 / MC14: a Technician holding run_maintenance (not manage_machines) reads this report for
    the machine types their in-house coverage names, and nothing else."""
    from apps.accounts import rbac
    from apps.makerspaces.guards import require_module
    from apps.operations.reports_common import report_spaces
    if actor is None or makerspace_id is None or rbac.can(actor, rbac.Action.MANAGE_MACHINES, makerspace_id):
        return None
    if not rbac.can(actor, rbac.Action.RUN_MAINTENANCE, makerspace_id):
        return None
    found = []
    for space in report_spaces(makerspace_id, "machines", "machines.maintenance"):
        require_module(space, "machines")
        found.append(space)
    return found


def build_maintenance_activity(makerspace_id, *, limit=None, date_range=None, grain="day", actor=None):
    from apps.maintenance.repairs import authority
    rows = []
    technician = _technician_spaces(makerspace_id, actor)
    if technician is not None:
        from apps.machines import role_scope
        source = ((space, role_scope.EXEMPT) for space in technician)
    else:
        source = spaces(makerspace_id, ("machines", "machines.maintenance"), actor)
    for space, scope in source:
        today = timezone.now().astimezone(ZoneInfo(space.timezone)).date()
        catalog = {m.pk: m for m in machines(space, scope).select_related("machine_type")}
        if technician is not None:
            catalog = {pk: m for pk, m in catalog.items() if authority.technician_covers(
                actor, space.pk, "run_maintenance", "machine", m)}
        schedules = {s["machine_id"]: s for s in MaintenanceSchedule.objects.filter(
            machine_id__in=catalog, is_active=True,
        ).order_by().values("machine_id").annotate(
            active=Count("pk"), overdue=Count("pk", filter=calendar_due_q(today)),  # r2 F5: the tile's date rule
        )}
        groups = defaultdict(list)
        logs = apply_range(MaintenanceLog.objects.filter(machine_id__in=catalog), "performed_at", date_range)
        logs = with_cost_currency(logs).annotate(period=period_expression("performed_at", grain, makerspace=space))
        for log in logs.order_by("performed_at", "id").values("machine_id", "period", "performed_at", "cost", "currency"):
            groups[(log["machine_id"], log["period"].date().isoformat())].append(log)
        # A null period is the current schedule snapshot; never repeat snapshots
        # in each historic bucket where a chart would accidentally sum them.
        for machine_id, machine in catalog.items():
            schedule = schedules.get(machine_id, {})
            rows.append({"makerspace_id": machine.makerspace_id, "period": None, "machine_id": machine_id,
                         "machine_name": machine.name, "machine_type": machine.machine_type.name, "is_active": machine.is_active,
                         "active_schedules": schedule.get("active", 0), "overdue_schedules": schedule.get("overdue", 0)})
        for (machine_id, period), logs in sorted(groups.items()):
            machine = catalog[machine_id]
            rows.extend(_cost_rows(machine, period, logs))
    return result(FIELDS, rows, makerspace_id, limit, limitations="Costs are grouped by machine, period and currency. Null period contains current schedule counts.")


def _cost_rows(machine, period, logs):
    currencies = {log["currency"] for log in logs if log["cost"] is not None}
    uncosted_currency = next(iter(currencies)) if len(currencies) == 1 else ""
    by_currency = defaultdict(list)
    for log in logs:
        currency = log["currency"] if log["cost"] is not None else uncosted_currency
        by_currency[currency].append(log)
    for currency, logs in sorted(by_currency.items()):
        costs = [log["cost"] for log in logs if log["cost"] is not None]
        total = sum(costs, Decimal(0)) if costs and currency != "unknown" else None
        gaps = len(logs) - 1
        days = Decimal(str((logs[-1]["performed_at"] - logs[0]["performed_at"]).total_seconds())) / 86400
        yield {
            "makerspace_id": machine.makerspace_id, "period": period, "machine_id": machine.pk,
            "machine_name": machine.name, "machine_type": machine.machine_type.name, "is_active": machine.is_active,
            "log_count": len(logs), "costed_log_count": len(costs), "total_cost": total,
            "average_cost": total / len(costs) if total is not None else None,
            "last_performed_at": logs[-1]["performed_at"],
            "average_interval_days": float(days / gaps) if gaps else None,
            "currency": currency or None, "_interval_total_days": days, "_interval_gap_count": gaps,
        }
