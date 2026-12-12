"""Lane B shard 01 (decision 922): staff membership mounts (plan archive).

Every mount is a staff service mount: the seeded staff actor drives it, the world's plain member of the same space is
the denial principal, and each declaration is re-derived from live source and proven by execution (both transports).
"""
from uuid import uuid4

from tests.census.generated_service_effects_census_D09 import Effect, register
from tests.census.generated_service_setup_census_D09 import enable_features

_SPACE_URL = {"browser": (404, "not_found"), "native": (403, "permission_denied")}
# a1861f5ee: a missing id on a staff route refuses exactly like a foreign one; the native client's object-addressed
# refusal is the uniform 403 (decision 625), the browser keeps the concealing 404.
_PK_URL = {"browser": (404, "not_found"), "native": (403, "permission_denied")}

def plan_live(world):
    from apps.makerspaces.models import MembershipPlan

    return {"pk": MembershipPlan.objects.create(makerspace=world.space, name=f"Census {uuid4().hex[:6]}", interval="monthly").pk}


register("apps.admin_api.views_membership_plan_archive.MembershipPlanArchiveView", "POST", Effect(
    audit=("membership.plan_archived",), tables=("makerspaces.MembershipPlan",), rows={"makerspaces.MembershipPlan": {}},
    scope={"makerspaces.MembershipPlan": {"makerspace": "space"}}, after={"makerspaces.MembershipPlan": {"archived_at": "set"}},
    bodyless=True, object_keys=("pk",), actions=("manage_makerspace",), gates=("membership",), setup=plan_live, outsider=_SPACE_URL, missing=_PK_URL,
))
