"""Decision 980 (COMP-4) audit meta ids: notices, lost items, pauses, memberships and terms travel with the space."""
from .audit_references_targets import AuditReference, AuditReferenceDisposition

R = AuditReferenceDisposition.REMAP
NOTICE, ITEM, FREEZE = "notifications.SpaceNotice", "makerspaces.LostFoundItem", "makerspaces.MembershipFreeze"
MEMBERSHIP, TERM = "makerspaces.MakerspaceMembership", "makerspaces.MembershipTerm"

EDGES = {
    **{(action, "notice_id"): AuditReference(R, NOTICE)
       for action in ("notice.posted", "notice.updated", "notice.removed", "notice.dismissed", "notice.announced",
                      "notice.announce_skipped",
                      "notice.image_set", "notice.image_cleared")},
    ("notice.posted", "unit_id"): AuditReference(R, "makerspaces.MemberUnit"),
    **{(action, "asset_id"): AuditReference(R, "makerspaces.MakerspacePublicPageAsset")
       for action in ("notice.image_set", "notice.image_cleared")},
    **{(action, "item_id"): AuditReference(R, ITEM)
       for action in ("lost_found.logged", "lost_found.updated", "lost_found.claim_requested", "lost_found.claimed", "lost_found.claim_declined",
                      "lost_found.disposed")},
    **{(action, "membership_id"): AuditReference(R, MEMBERSHIP)
       for action in ("membership.freeze_started", "membership.freeze_ended")},
    **{(action, "freeze_id"): AuditReference(R, FREEZE)
       for action in ("membership.freeze_started", "membership.freeze_ended")},
    ("membership.freeze_started", "term_id"): AuditReference(R, TERM),
    ("membership.freeze_ended", "term_ids"): AuditReference(R, TERM),
}
