"""Account-merge disposition for decision 989 (application-form files)."""

from .merge_registry_types import REPOINT as R

ROWS = (
    (R, "makerspaces.MembershipApplicationFile", "owner",
     "An application upload belongs to the person; the merged-away account's files move to the survivor."),
)
