"""Account-merge dispositions for the L4 membership lifecycle models (release 2)."""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R, UNIQUE_RESOLVE as U
from apps.accounts.constants import MERGE_MUTABLE_ATTRIBUTION_REASON

ROWS = (
    (K, "makerspaces.MembershipTermStatusEvent", "actor", "Append-only term history; actor_ids_for follows the alias."),
    (R, "makerspaces.MembershipRecord", "updated_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "makerspaces.MembershipTitleAssignment", "assigned_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (K, "makerspaces.MembershipErasureRequest", "holder",
     "A walk-in's privacy request stays with the record it was made for; actor_ids_for follows the alias."),
    (R, "makerspaces.MembershipErasureRequest", "decided_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "makerspaces.MembershipImportBatch", "created_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (R, "makerspaces.ImportedMember", "created_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
    (U, "makerspaces.MembershipSummaryOptOut", "user",
     "One opt-out per person and space; survivor wins, the loser stays on the shell."),
    (R, "makerspaces.MembershipInviteLink", "created_by", MERGE_MUTABLE_ATTRIBUTION_REASON),
)
