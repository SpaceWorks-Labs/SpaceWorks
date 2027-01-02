"""Which people a staff member may hand claim codes to (decisions 730, 960).

A role limited to a unit or a group issues, lists and revokes codes only for the people it leads. A membership
the space does not have and one outside the actor's scope get the same 404, so member ids cannot be probed.
"""
from rest_framework.exceptions import NotFound

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import allowed_member_ids, member_in_scope
from apps.makerspaces.models import MakerspaceMembership

ACTION = rbac.Action.ISSUE_DIRECT_LOAN


def require_in_scope(actor, makerspace_id, membership_id):
    membership = MakerspaceMembership.objects.filter(pk=membership_id, makerspace_id=makerspace_id).first()
    if membership is None or not member_in_scope(actor, membership, ACTION):
        raise NotFound()


def narrow_codes(claims, actor, makerspace_id):
    in_scope = allowed_member_ids(actor, makerspace_id, ACTION)
    return claims if in_scope is None else claims.filter(membership_id__in=in_scope)
