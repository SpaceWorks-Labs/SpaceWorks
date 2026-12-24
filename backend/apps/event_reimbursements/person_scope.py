"""Whose reimbursements a staff member may see and decide.

Unit-limited staff see and act on their own unit's people only (decision 2196). Anyone else, a
person with no membership included, answers exactly like a missing row. The rule that nobody
acts on their own reimbursement is ``payments.event_payouts.authority.refuse_own``.
"""
from apps.accounts import rbac
from apps.events.unit_scope import ACTION as MANAGE_EVENTS
from apps.makerspaces.member_unit_scope import is_narrowed, narrow_user_queryset, require_space_wide


def _action(finance):
    return rbac.Action.VIEW_FINANCE if finance else MANAGE_EVENTS


def narrow(rows, actor, event, finance, user_lookup="member_id"):
    """``rows`` the actor may be shown; untouched for staff without a unit limit."""
    return narrow_user_queryset(rows, actor, event.makerspace_id, user_lookup, _action(finance))


def sees_pool(actor, event, finance):
    """The event's budget belongs to the whole space: a unit-limited reviewer is not told how much is left (2296)."""
    return not is_narrowed(actor, event.makerspace_id, _action(finance))


def require_budget(actor, event):
    """Reading or changing the event's travel budget needs whole-space finance authority (decision 2296)."""
    require_space_wide(actor, event.makerspace_id, rbac.Action.VIEW_FINANCE)
