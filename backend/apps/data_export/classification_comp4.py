"""Decision 980 (COMP-4): literal export classification for the notice board, membership pause and lost and found.

* Space notices are the space's own public-facing content and travel with it; their authors are authorship only
  (SET_NULL). A dismissal is one member's own row (subject: `user`).
* A pause is the member's own accountability record (subject: the membership's user) and travels with the space;
  it references `MakerspaceMembership` and `MembershipTerm`.
* A lost-and-found item belongs to the space. The member who asked for it, and the one it was handed to, are
  data subjects of that row (a subject export lists the items where they appear).
"""
from .types import TenantPredicate as P

FIELDS = {
    "notifications.SpaceNotice": "id makerspace unit title body link_url link_label pinned image_asset image_alt audience starts_at ends_at "
                                 "created_by updated_by removed_by removed_at announced_at created_at updated_at",
    "notifications.SpaceNoticeDismissal": "id notice makerspace user dismissed_at",
    "makerspaces.MembershipFreeze": "id makerspace membership term status starts_at resume_at resumed_at "
                                    "shifted_seconds reason requested_by_member created_by resumed_by created_at",
    "makerspaces.LostFoundItem": "id makerspace description details found_on found_location status "
                                 "claim_requested_by claim_requested_at claim_note claimed_by claimed_by_name "
                                 "claimed_at disposed_at disposal_note logged_by resolved_by created_at updated_at",
}
DATASETS = {
    "notifications.SpaceNotice": ("notifications/space_notices.csv", P(("makerspace",))),
    "notifications.SpaceNoticeDismissal": ("notifications/space_notice_dismissals.csv", P(("makerspace",))),
    "makerspaces.MembershipFreeze": ("members/membership_pauses.csv", P(("makerspace",))),
    "makerspaces.LostFoundItem": ("members/lost_found_items.csv", P(("makerspace",))),
}
SUBJECT_PATHS = {
    "notifications.SpaceNoticeDismissal": ("user",),
    "makerspaces.MembershipFreeze": ("membership__user",),
    "makerspaces.LostFoundItem": ("claim_requested_by", "claimed_by"),
}
RELATIONAL_USER_FIELDS = frozenset({
    ("notifications.SpaceNotice", "created_by"),
    ("notifications.SpaceNotice", "updated_by"),
    ("notifications.SpaceNotice", "removed_by"),
    ("notifications.SpaceNoticeDismissal", "user"),
    ("makerspaces.MembershipFreeze", "created_by"),
    ("makerspaces.MembershipFreeze", "resumed_by"),
    ("makerspaces.LostFoundItem", "claim_requested_by"),
    ("makerspaces.LostFoundItem", "claimed_by"),
    ("makerspaces.LostFoundItem", "logged_by"),
    ("makerspaces.LostFoundItem", "resolved_by"),
})
