"""Account-merge dispositions for lane r2-peoples-choice (#181 S3)."""

from .merge_registry_types import KEEP_ON_SHELL as K
from apps.accounts.constants import MERGE_STAFF_DECISION_HISTORY_REASON

_BALLOT = ("A ballot stays with the account that cast it: one vote per account per event is a database "
           "constraint, so a merge never moves, doubles or collides a vote.")

ROWS = (
    (K, "events.PeoplesChoiceVote", "voter", _BALLOT),
    (K, "events.PeoplesChoiceVote", "voided_by", MERGE_STAFF_DECISION_HISTORY_REASON),
    (K, "events.PeoplesChoiceResult", "published_by", MERGE_STAFF_DECISION_HISTORY_REASON),
)
