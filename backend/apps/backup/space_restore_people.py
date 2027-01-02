"""Who a restore preview or report names, for a platform administrator without a personal data window (B21 r8 F4).

The stored ones keep the names: the managers of the space read them, and a window opened later shows them again.
"""
from apps.accounts.pii_presentation import MASK, pii_visible


def _masked(rows):
    # The page prints the row number only where nobody is named, so the dots bring it along.
    return [{**row, "person": f"{MASK} (#{row['pk']})" if row.get("pk") else MASK} if row.get("person") else row
            for row in rows]


def as_seen_by(viewer, makerspace_id, summary):
    """``summary`` is the preview or the report of a one-space restore."""
    if not summary or pii_visible(viewer, makerspace_id):
        return summary
    shown = dict(summary)
    if shown.get("tickets_cancelled"):
        shown["tickets_cancelled"] = _masked(shown["tickets_cancelled"])
    payments = shown.get("payments_without_subject")
    if payments:
        shown["payments_without_subject"] = {**payments, "rows": _masked(payments.get("rows", ()))}
    return shown
