"""Shared maintenance-cost helpers; the legacy builder was retired (line-operations-02-r2 F1, use reports_machine_maintenance_v2)."""
from decimal import Decimal

from django.db.models import CharField, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, NullIf
from django.utils import timezone

from apps.payments.money import money_text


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
