"""Decisions 978-982 audit meta ids: a hide names the member's membership, which travels with the space and remaps."""
from .audit_references_targets import AuditReference, AuditReferenceDisposition

EDGES = {
    ("showcase.skill_hidden", "membership_id"): AuditReference(
        AuditReferenceDisposition.REMAP, "makerspaces.MakerspaceMembership"),
    ("showcase.skill_restored", "membership_id"): AuditReference(
        AuditReferenceDisposition.REMAP, "makerspaces.MakerspaceMembership"),
    # Projects belong to the member's ACCOUNT (makerspaces.AccountProject), which never travels in a tenant dump, so the id
    # is only a source-local snapshot (INTEGRATE-2: registered after the lane added the audit rows).
    **{(action, "project_id"): AuditReference(AuditReferenceDisposition.SOURCE_LOCAL_SNAPSHOT, None) for action in (
        "member.project_created", "member.project_updated", "member.project_deleted", "member.project_image_changed",
        "member.project_teammate_added", "member.project_teammate_removed", "showcase.project_hidden",
        "member.project_invite_sent", "member.project_invite_accepted", "member.project_invite_declined")},
    # A teammate block names the project owner's account; accounts never travel in a tenant dump (source-local snapshot).
    ("member.project_block_lifted", "owner_id"): AuditReference(AuditReferenceDisposition.SOURCE_LOCAL_SNAPSHOT, "accounts.User"),
}
