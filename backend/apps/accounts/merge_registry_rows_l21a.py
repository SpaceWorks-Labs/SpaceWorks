"""Account-merge dispositions for lane L21a (applications, review stages, attendance, crew, lists)."""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R, UNIQUE_RESOLVE as U
from apps.accounts.constants import MERGE_DECISION_HISTORY_REASON, MERGE_MUTABLE_ATTRIBUTION_REASON

_PERSON = ("One live panel seat or crew place per person and event; it moves to the survivor unless the "
           "survivor already holds one, and the loser stays on the shell.")

ROWS = (
    (K, "events.AdmissionStage", "created_by", MERGE_DECISION_HISTORY_REASON),
    (U, "events.AdmissionStageReviewer", "reviewer", _PERSON),
    (K, "events.AdmissionStageReviewer", "added_by", MERGE_DECISION_HISTORY_REASON),
    (K, "events.AdmissionStageAssignment", "reviewer", MERGE_DECISION_HISTORY_REASON),
    (K, "events.AdmissionStageEntry", "actor", MERGE_DECISION_HISTORY_REASON),
    (R, "events.EventParticipationSettings", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "events.EventAttendanceRound", "sent_by", MERGE_DECISION_HISTORY_REASON),
    (U, "events.EventCrewMember", "member", _PERSON),
    (K, "events.EventCrewMember", "decided_by", MERGE_DECISION_HISTORY_REASON),
    (K, "events.EventCheckInList", "created_by", MERGE_DECISION_HISTORY_REASON),
    (K, "events.EventCheckInListScan", "actor", MERGE_DECISION_HISTORY_REASON),
    (K, "events.EventCheckInListScan", "undone_by", MERGE_DECISION_HISTORY_REASON),
)
