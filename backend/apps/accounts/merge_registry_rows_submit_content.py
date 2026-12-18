"""Account-merge dispositions for lane r2-submit-content (stage shortlists #179, deadline extensions #180 S2)."""

from .merge_registry_types import KEEP_ON_SHELL as K
from apps.accounts.constants import MERGE_STAFF_DECISION_HISTORY_REASON


ROWS = (
    (K, "events.StageShortlist", "created_by", MERGE_STAFF_DECISION_HISTORY_REASON),
    (K, "events.StageShortlistAnnouncement", "published_by", MERGE_STAFF_DECISION_HISTORY_REASON),
    (K, "events.StageExtension", "created_by", MERGE_STAFF_DECISION_HISTORY_REASON),
)
