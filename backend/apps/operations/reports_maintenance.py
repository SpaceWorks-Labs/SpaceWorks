from decimal import Decimal

from django.db.models import CharField, Count, DateTimeField, F, IntegerField, Max, Min, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, NullIf
from django.utils import timezone

from apps.machines.models import Machine
from apps.operations.report_types import ReportResult
from apps.operations.report_scope import scoped_ids
from apps.payments.money import money_text, trim_money


FIELDS = (
    "machine_id", "machine_name", "machine_type", "is_active", "log_count",
    "costed_log_count", "total_cost", "average_cost", "last_performed_at",
    "average_interval_days", "active_schedules", "overdue_schedules", "costs_by_currency",
)


def with_cost_currency(logs):
    from apps.maintenance.ledger import SOURCE_MACHINE
    from apps.payments.models_ledger_entries import LedgerEntry

    entry_currency = LedgerEntry.objects.filter(
        makerspace_id=OuterRef("machine__makerspace_id"), kind=LedgerEntry.Kind.EXPENSE,
        source_kind=SOURCE_MACHINE, source_id=Cast(OuterRef("pk"), CharField()),
    ).order_by(F("voided_at").asc(nulls_first=True), "-pk").values("currency")[:1]
    return logs.annotate(currency=Coalesce(
        Subquery(entry_currency), NullIf("cost_currency", Value("")), Value("unknown"),
    ))


def maintenance_costs(logs, group_field):
    rows = with_cost_currency(logs.filter(cost__isnull=False)).exclude(currency="unknown").order_by().values(
        group_field, "currency",
    ).annotate(total=Sum("cost"))
    grouped = {}
    for row in rows:
        grouped.setdefault(row[group_field], {})[row["currency"]] = row["total"]
    return grouped


def combine_costs(groups):
    totals = {}
    for group in groups:
        for currency, amount in group.items():
            totals[currency] = totals.get(currency, Decimal(0)) + amount
    return dict(sorted(totals.items()))


def cost_summary(costs):
    return ", ".join(f"{currency.upper()} {money_text(amount)}" for currency, amount in sorted(costs.items())) or None


def _space_today(makerspace_id):
    """m13: the space's own local date for a single-space report (the server date only for an aggregate)."""
    if makerspace_id is None:
        return timezone.localdate()
    from apps.makerspaces.local_time import to_local
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.filter(pk=makerspace_id).first()
    return to_local(space, timezone.now()).date() if space is not None else timezone.localdate()


def build_maintenance_activity(makerspace_id, *, limit=None, date_range=None):
    from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule

    aggregate = makerspace_id is None
    today = _space_today(makerspace_id)
    log_filter = Q()
    if date_range:
        start, end = date_range
        if start is not None:
            log_filter &= Q(performed_at__gte=start)
        if end is not None:
            log_filter &= Q(performed_at__lt=end)
    logs = MaintenanceLog.objects.filter(machine_id=OuterRef("pk")).filter(log_filter).values("machine_id")
    log_stats = logs.annotate(
        count=Count("id"), costed=Count("id", filter=Q(cost__isnull=False)),
        first=Min("performed_at"), last=Max("performed_at"),
    )
    schedules = MaintenanceSchedule.objects.filter(machine_id=OuterRef("pk"), is_active=True).values("machine_id").annotate(
        active=Count("id"), overdue=Count("id", filter=Q(next_due__lt=today)),
    )
    qs = Machine.objects.filter(
        makerspace_id__in=scoped_ids(makerspace_id, "machines", "machines.maintenance")
    ).values("id", "makerspace_id", "name", "machine_type__name", "is_active").annotate(
        logs=Coalesce(Subquery(log_stats.values("count")[:1], output_field=IntegerField()), Value(0)),
        costed=Coalesce(Subquery(log_stats.values("costed")[:1], output_field=IntegerField()), Value(0)),
        first=Subquery(log_stats.values("first")[:1], output_field=DateTimeField()),
        last=Subquery(log_stats.values("last")[:1], output_field=DateTimeField()),
        active=Coalesce(Subquery(schedules.values("active")[:1], output_field=IntegerField()), Value(0)),
        overdue=Coalesce(Subquery(schedules.values("overdue")[:1], output_field=IntegerField()), Value(0)),
    )
    rows = list(qs)
    costs = maintenance_costs(
        MaintenanceLog.objects.filter(machine_id__in=[row["id"] for row in rows]).filter(log_filter),
        "machine_id",
    )
    records = [_record(row, aggregate, costs.get(row["id"], {})) for row in rows]
    records.sort(key=lambda row: _sort_key(row, aggregate))
    if limit is not None:
        records = records[:limit]
    fields = (("makerspace_id",) + FIELDS) if aggregate else FIELDS
    return ReportResult(fields, records)


def _record(row, aggregate, costs):
    interval = None
    interval_total_days = None
    interval_gap_count = max(row["logs"] - 1, 0)
    if row["logs"] >= 2:
        elapsed = row["last"] - row["first"]
        interval_total_days = (
            Decimal(elapsed.days)
            + Decimal(elapsed.seconds) / Decimal(86400)
            + Decimal(elapsed.microseconds) / Decimal(86_400_000_000)
        )
        interval = round(float(interval_total_days / interval_gap_count), 2)
    total = next(iter(costs.values())) if len(costs) == 1 else None
    record = {
        "machine_id": row["id"], "machine_name": row["name"],
        "machine_type": row["machine_type__name"], "is_active": row["is_active"],
        "log_count": row["logs"], "costed_log_count": row["costed"],
        "total_cost": trim_money(total) if total is not None else None,
        "average_cost": trim_money(total / row["costed"]) if total is not None else None,
        "costs_by_currency": dict(sorted(costs.items())),
        "last_performed_at": row["last"], "average_interval_days": interval,
        "active_schedules": row["active"], "overdue_schedules": row["overdue"],
        # Numerator and denominator for the organization interval average.
        "_interval_total_days": interval_total_days,
        "_interval_gap_count": interval_gap_count,
    }
    if aggregate:
        record["makerspace_id"] = row["makerspace_id"]
    return record


def _sort_key(row, aggregate):
    prefix = (row["makerspace_id"],) if aggregate else ()
    return (*prefix, -row["overdue_schedules"], -row["log_count"], row["machine_name"], row["machine_id"])
