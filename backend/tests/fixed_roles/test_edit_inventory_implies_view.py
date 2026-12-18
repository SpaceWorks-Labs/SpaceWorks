"""UI-FIX-ROLES M3: holding edit_inventory also holds view_inventory.

Every inventory list endpoint (categories, transfers, products) checks VIEW_INVENTORY, so a custom
role granted only EDIT_INVENTORY used to be shown write tabs whose list calls 403. The implication is
the same shape as the other edit/view pairs in `rbac_actions.IMPLIED_ACTIONS`. No database.
"""
from apps.accounts import rbac
from apps.accounts.rbac_actions import Action, actions_satisfying


def test_edit_inventory_expands_to_view_inventory():
    assert rbac.expand_implied_actions({"edit_inventory"}) == {"edit_inventory", "view_inventory"}


def test_view_inventory_alone_does_not_gain_edit():
    assert rbac.expand_implied_actions({"view_inventory"}) == {"view_inventory"}


def test_a_stored_edit_grant_satisfies_a_view_query():
    # The reverse direction is what scoped database filters use (JSON containment on stored grants).
    assert Action.EDIT_INVENTORY in actions_satisfying(Action.VIEW_INVENTORY)
    assert Action.VIEW_INVENTORY not in actions_satisfying(Action.EDIT_INVENTORY)


def test_the_implication_does_not_widen_into_handover_only_or_other_areas():
    effective = rbac.expand_implied_actions({"edit_inventory"})
    assert not effective & {"manage_qr", "accept_request", "issue_request", "manage_members", "view_audit"}
    assert not effective <= rbac.HANDOUT_ACTIONS  # edit_inventory is not a handout action
