"""Unit-limited finance staff see their own unit's payouts only (decisions 2204, 2219).

A payout belongs to its owner member; one outside the unit answers like a missing one.
"""
from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import allowed_user_ids, narrow_user_queryset

from .errors import require

ACTION = rbac.Action.VIEW_FINANCE


def narrow(queryset, actor, makerspace_id):
    return narrow_user_queryset(queryset, actor, makerspace_id, "owner_member_id", ACTION)


def is_limited(actor, makerspace_id):
    return allowed_user_ids(actor, makerspace_id, ACTION) is not None


def require_owners(actor, makerspace_id, owner_ids):
    allowed = allowed_user_ids(actor, makerspace_id, ACTION)
    require(allowed is None or all(owner in allowed for owner in owner_ids), "not_found", status=404)
