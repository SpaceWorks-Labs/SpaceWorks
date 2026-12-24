"""Two staff of one space: whoever `confine` limits works for unit IN only (decisions 2188, 2240)."""
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MembershipUnit, MemberUnit, StaffUnitScope
from tests.makerspaces.l4_helpers import features_on
from tests.rbac_f6_helpers import community_member


def units(space):
    features_on(space, "units", "unit_scoped_staff")
    return [MemberUnit.objects.create(makerspace=space, code=code, name=code, slug=code.lower(), path=f"/{code}/")
            for code in ("IN", "OUT")]


def confine(space, user, unit):
    staff = MakerspaceMembership.staff_tracks.get(makerspace=space, user=user)
    return StaffUnitScope.objects.create(makerspace=space, membership=staff, unit=unit)


def member_of(space, name, unit):
    membership = community_member(space, name)
    MembershipUnit.objects.create(makerspace=space, membership=membership, unit=unit)
    return membership


def refused(response):
    return response.status_code == 403 and response.json()["code"] == "unit_scope_forbids"
