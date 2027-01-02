"""Which lines of an applied count that were not applied were counted again later (screens-02a-r5 F5)."""
from collections import defaultdict

from django.db.models import Q

from apps.operations.models import StocktakeLedgerEntry, StocktakeLine, StocktakeSession
from apps.operations.services_stocktake_helpers import _lines_not_applied


def _settled_by(old, sessions, changed):
    """The newest later line that settled `old`: same item and condition, and applied (or without a difference).

    `sessions` holds the lines of each other applied count, `changed` the ids of the lines with a stock change.
    Line ids follow the order of counting, so a count that was only applied later but counted earlier settles nothing.
    """
    found = None
    for lines in sessions:
        skipped = set(_lines_not_applied(lines, changed))
        for line in lines:
            same_item = line.asset_id == old.asset_id if old.asset_id else (
                line.product_id == old.product_id and line.condition == old.condition)
            if same_item and line.pk > old.pk and line.pk not in skipped and (found is None or line.pk > found.pk):
                found = line
    return found


def lines_counted_again(stocktake, not_applied):
    """`[{line_id, counted_at}]` for the ids in `not_applied` whose item a newer applied count of the space settled."""
    if not not_applied:
        return []
    wanted = set(not_applied)
    old_lines = [line for line in stocktake.lines.all() if line.pk in wanted]
    later = StocktakeLine.objects.filter(
        Q(product_id__in=[line.product_id for line in old_lines if line.product_id])
        | Q(asset_id__in=[line.asset_id for line in old_lines if line.asset_id]),
        stocktake__makerspace_id=stocktake.makerspace_id, stocktake__status=StocktakeSession.Status.APPLIED,
    ).exclude(stocktake_id=stocktake.pk).select_related("stocktake").order_by("pk")
    sessions = defaultdict(list)
    for line in later:
        sessions[line.stocktake_id].append(line)
    changed = set(StocktakeLedgerEntry.objects.filter(stocktake_id__in=sessions).values_list("line_id", flat=True))
    rows = []
    for old in old_lines:
        settled = _settled_by(old, sessions.values(), changed)
        if settled is not None:
            count = settled.stocktake
            rows.append({"line_id": old.pk, "counted_at": count.completed_at or count.started_at})
    return rows
