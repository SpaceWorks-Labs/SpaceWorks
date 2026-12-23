"""Decision 248 / IN8: who reads the accountability page, and how much of it.

`manage_members` (the people page) reads everything; the Inventory Manager (`view_inventory`) reads the overdue and
repeat-damage rows only, read-only. Handout-only desks are refused by the shared resolvers either way.
"""

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action, require_action
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.operations import accountability


def accountability_for(user, makerspace_id):
    from .views_report_helpers import makerspace_for_members_view, refuse_handout_only
    if rbac.can(user, rbac.Action.MANAGE_MEMBERS, makerspace_id):
        makerspace = makerspace_for_members_view(user, makerspace_id)
        require_module(makerspace, "reports")
        require_action(user, rbac.Action.MANAGE_MEMBERS, makerspace.id)
        return accountability.accountability_data(makerspace.id, viewer=user)
    makerspace = gate_local_action(
        user, rbac.Action.VIEW_INVENTORY, Makerspace.objects.all(), field="id", pk=makerspace_id,
        before=lambda sid: require_module(sid, "reports"),
    )
    require_module(makerspace, "reports")
    refuse_handout_only(user, makerspace)
    return accountability.inventory_read_view(makerspace.id, viewer=user)
