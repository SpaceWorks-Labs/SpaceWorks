"""Decision 2304: a design prints the cards of the whole space, so staff limited to one unit only look at it.

Event cards, tickets and certificates belong to their event and are not limited here. Called by the services that
change a design, never by `authority.require_edit`: reading and previewing use that too and stay open.
"""
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import require_space_wide_any

from .models import CardDesign

CARDS = (rbac.Action.MANAGE_MEMBER_CARDS,)
#: What `authority.can_edit` accepts per limited domain.
EDIT_ACTIONS = {
    CardDesign.Domain.MEMBER_CARDS: CARDS,
    CardDesign.Domain.STAFF_CARDS: (rbac.Action.MANAGE_MEMBER_CARDS, rbac.Action.MANAGE_STAFF),
    CardDesign.Domain.ID_PROGRAMME: (rbac.Action.MANAGE_ID_PROGRAMMES,),
}
APPROVE_ACTIONS = (rbac.Action.APPROVE_CARD_DESIGNS,)


def require_whole_space_design(actor, design, *, approving=False):
    """403 `unit_scope_forbids` when the actor's right to change this design covers one unit only."""
    actions = EDIT_ACTIONS.get(design.domain)
    if actions is None:
        return
    actions = APPROVE_ACTIONS if approving else actions
    if design.domain == CardDesign.Domain.MEMBER_CARDS and design.organization_id:
        from .org_default import in_use_space_ids
        require_whole_spaces(actor, in_use_space_ids(design.organization_id), actions)
    else:
        require_space_wide_any(actor, design.makerspace_id, actions)


def may_change(actor, design, *, approving=False):
    """The screens' form of the rule: False shows the design read-only."""
    try:
        require_whole_space_design(actor, design, approving=approving)
    except PermissionDenied:
        return False
    return True


def require_whole_spaces(actor, space_ids, actions=CARDS):
    """The same for an organisation default, which prints in every space it owns."""
    from apps.tenant_rls.context import reach_context

    # The actor's limits in the other owned spaces are invisible from a request bound to one of them.
    with reach_context(space_ids, label="card_designs.whole_space"):
        for space_id in space_ids:
            require_space_wide_any(actor, space_id, actions)


def history_action(design):
    """The action a reader of this design's history is judged by."""
    return EDIT_ACTIONS.get(design.domain, (rbac.Action.MANAGE_EVENTS,))[0]
