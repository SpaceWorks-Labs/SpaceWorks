"""Stable explicit import surface for membership lifecycle services."""
from apps.makerspaces import role_services
from apps.makerspaces.membership_helpers import (
    MembershipOutcome, normalized_email, _eligible_user, _approvable_user,
    _is_community_invitation, _member_role, _outcome,
)
from apps.makerspaces.membership_legacy import invite_membership, refer_membership
from apps.makerspaces.membership_admission import request_membership, claim_invitation, approve_request
from apps.makerspaces.membership_revocation import revoke_membership, revoke_request
from apps.makerspaces.membership_verification import (
    set_can_refer, set_can_verify, unverify_member, verify_member,
)


def change_role(actor, membership, assigned_role):
    roles = list(assigned_role) if isinstance(assigned_role, (list, tuple)) else [assigned_role]
    return role_services.set_membership_roles(
        makerspace=membership.makerspace, actor=actor, membership=membership, roles=roles,
        audit_membership_change=True,
    )
