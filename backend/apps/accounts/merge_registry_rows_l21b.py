"""Account-merge dispositions for lane L21b (finalists, prize payouts)."""

from .merge_registry_types import KEEP_ON_SHELL as K
from apps.accounts.constants import MERGE_STAFF_DECISION_HISTORY_REASON

_PAYEE = "Append-only money record: the winner a payout was recorded for stays exactly as recorded."

ROWS = (
    (K, "events.FinalistAdvance", "created_by", MERGE_STAFF_DECISION_HISTORY_REASON),
    (K, "events.FinalistAnnouncement", "published_by", MERGE_STAFF_DECISION_HISTORY_REASON),
    (K, "events.HackathonPrizePayout", "recipient", _PAYEE),
    (K, "events.HackathonPrizePayout", "recorded_by", MERGE_STAFF_DECISION_HISTORY_REASON),
)
