"""The "no thanks" mark of an automatic To-Buy draft (decision 2234).

`restock_declined` lives on the stock row an automatic draft is raised for: an item consumable, a
machine's own consumable or a consumable pool. Staff set it by cancelling or deleting the draft
(`procurement/restock_declines.py`); every writer of the count calls `rearm`, which clears it once the
stock was above its point. A shop variant needs no mark: its draft is raised only when the count
crosses the point (`availability_shop._after_drop`), never for a count that merely stays low.
"""


def rearm(row, before, after, point):
    """Clear the mark when the count crossed `point`, either way: it was, or now is, restocked."""
    if point is not None and (before > point) != (after > point):
        type(row).objects.filter(pk=row.pk, restock_declined=True).update(restock_declined=False)
        row.restock_declined = False
