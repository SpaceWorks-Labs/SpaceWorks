"""Exact successful DTOs whose `code` is domain data, not an error envelope."""
from tests.census.inventory_census_D07 import answer

# Independent serializer contracts: InviteSerializer (one-time creation code),
# ShortLinkSerializer and BoxSerializer. Never infer these from an HTTP result.
SUCCESS_CODES = {
    ("apps.events.views_invites.EventInviteListView", "POST"): 201,
    ("apps.events.views_short_links_admin.EventShortLinkView", "POST"): 201,  # created; 200 only on replay
    ("apps.events.views_short_links_admin.EventShortLinkRegenerateView", "POST"): 200,
    ("apps.operations.views_containers.ContainerDetailView", "GET"): 200,
    ("apps.operations.views_containers.ContainerDetailView", "PATCH"): 200,
    ("apps.operations.views_containers.ContainerMoveView", "POST"): 200,
    # The member-unit DTO carries a `code` DATA field (the unit code); `MemberUnitDetailSerializer.code` is the contract.
    ("apps.admin_api.views_member_units.MemberUnitDetailView", "GET"): 200,
    ("apps.admin_api.views_member_units.MemberUnitDetailView", "PATCH"): 200,
    ("apps.admin_api.views_member_units.MemberUnitMoveView", "POST"): 200,
    ("apps.admin_api.views_member_units.MemberUnitArchiveView", "POST"): 200,
    ("apps.admin_api.views_member_units.MemberUnitRestoreView", "POST"): 200,
}


def control_answer(op, response):
    cls = getattr(getattr(op, "callback", None), "cls", None)
    key = (cls.__module__ + "." + cls.__qualname__, op.method) if cls else None
    data = getattr(response, "data", None)
    if (key in SUCCESS_CODES and response.status_code == SUCCESS_CODES[key]
            and isinstance(data, dict) and "detail" not in data):
        if isinstance(data.get("code"), str) and data["code"]:
            return response.status_code, None
        # 1290 sweep: an empty business code is no success; the Box/short-link/invite code generators never emit one (backend/apps/boxes/models.py:12)
        return response.status_code, "__unexpected_body__"
    return answer(response)
