"""Event payouts in the capture-bound money fingerprint.

An approved obligation is money the space owes a person, and an entry is money already sent. A
payout recorded, amended, approved or put on hold after the freeze would let the target pay the
same person twice, so all three take part. Each key is omitted when empty, so a space that never
owed a payout keeps its existing fingerprint.
"""

from .money_digest_r2_l6 import _rows


def payout_money_rows(makerspace_id, using="default"):
    from django.apps import apps

    get = apps.get_model
    parts = {
        "payout_obligations": _rows(get("payments.EventPayoutObligation"), using,
                                    ("id", "state", "currency", "approved_minor", "version", "eligibility_status",
                                     "eligibility_revision"),
                                    makerspace_id=makerspace_id),
        "payout_entries": _rows(get("payments.EventPayoutEntry"), using,
                                ("id", "obligation_id", "amount_minor", "currency", "method", "reference", "paid_at",
                                 "amends_id", "is_void"),
                                obligation__makerspace_id=makerspace_id),
        "payout_holds": _rows(get("payments.PayoutHold"), using,
                              ("id", "obligation_id", "kind", "action", "releases_id", "hold_until"),
                              obligation__makerspace_id=makerspace_id),
    }
    return {key: rows for key, rows in parts.items() if rows}
