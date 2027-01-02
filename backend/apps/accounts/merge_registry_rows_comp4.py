"""Account-merge dispositions for decision 980 (COMP-4): notice board, membership pause, lost and found."""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R, UNIQUE_RESOLVE as U

ROWS = (
    (R, "notifications.SpaceNotice", "created_by updated_by removed_by", "Mutable attribution; moves to the survivor."),
    (U, "notifications.SpaceNoticeDismissal", "user",
     "One dismissal per notice and person; the survivor's wins, the loser's stays on the shell."),
    (K, "makerspaces.MembershipFreeze", "created_by resumed_by",
     "A pause is accountability history; actor_ids_for follows the alias."),
    (R, "makerspaces.LostFoundItem", "claim_requested_by claimed_by logged_by resolved_by",
     "The person an item was handed to, and the staff who handled it, follow the survivor."),
)
