"""One rule for whose guest pass staff read by name (decision 2429): it follows the HOLDER, never the sponsor.

The pass list, the staff search and the guest pass report all ask here. Staff limited to a unit or grouping read the
holders inside it; a guest without a membership is in no unit, so their name stays with staff of the whole space.
"""
from apps.accounts.rbac import Action
from apps.makerspaces import member_unit_scope


def with_known_holder(passes, actor, makerspace_id):
    """The passes of `passes` whose holder `actor` may read by name."""
    return member_unit_scope.narrow_user_queryset(passes, actor, makerspace_id, "holder_id", Action.MANAGE_MEMBERS)
