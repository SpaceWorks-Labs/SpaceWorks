"""Prepared report signatures include retained member reach while its switch is live."""
from hashlib import sha256

import pytest
from apps.groupings.models import (
    GroupingDimension,
    GroupingValue,
    MembershipGroupingValue,
    StaffGroupingScope,
)
from apps.makerspaces.models_member_units import (
    MembershipUnit,
    MemberUnit,
    StaffUnitScope,
)
from apps.operations.report_export_authority import _member_reach
from tests.accounts.account_factories import make_staff
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.operations.report_registry import REPORT_REGISTRY
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports, pytest.mark.area_membership]
UNIT = "membership.unit_scoped_staff"
GROUPING = "membership.grouping_scoped_staff"


@pytest.mark.parametrize("feature,upstream", [
    (UNIT, "membership"), (UNIT, f"feature:{UNIT}"), (GROUPING, f"feature:{GROUPING}"),
])
def test_report_reach_reads_scope_switches_and_keeps_only_reachable_members(feature, upstream):
    space = world("d13-report-member-reach", {"reports", "membership"}, features={feature})
    actor = make_staff(space, username="d13-report-reach-staff")
    # Somebody keeps the whole space: a limit never applies to the last such manager (decision of unit-scope-3 L1).
    make_staff(space, username="d13-report-reach-whole")
    staff = MakerspaceMembership.staff_tracks.get(makerspace=space, user=actor)
    inside = community_member(space, "d13-report-inside")
    outside = community_member(space, "d13-report-outside")

    if feature == UNIT:
        unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", path="/N/")
        scope = StaffUnitScope.objects.create(makerspace=space, membership=staff, unit=unit)
        assignment = MembershipUnit.objects.create(makerspace=space, membership=inside, unit=unit)
    else:
        dimension = GroupingDimension.objects.create(makerspace=space, name="District", slug="district")
        value = GroupingValue.objects.create(makerspace=space, dimension=dimension, name="North",
                                             slug="north", path="/north/")
        scope = StaffGroupingScope.objects.create(makerspace=space, membership=staff, value=value)
        assignment = MembershipGroupingValue.objects.create(makerspace=space, membership=inside,
                                                            dimension=dimension, value=value)
    digest = sha256(f"{inside.pk}\n".encode()).hexdigest()
    empty = sha256(b"").hexdigest()
    expected = [(action, digest, empty) for action in (None, "manage_members", "view_audit", "view_finance")]
    definition = REPORT_REGISTRY["recently-added"]

    def call():
        space.refresh_from_db()
        return _member_reach(actor, space, definition)

    reader_cycle(
        space, upstream, call, expected_on=expected, expected_off=None,
        readers={("apps/operations/report_export_authority.py", "_member_reach")},
        retained=(type(scope).objects.filter(pk=scope.pk), type(assignment).objects.filter(pk=assignment.pk),
                  MakerspaceMembership.objects.filter(pk__in=[inside.pk, outside.pk]),
                  MembershipRequest.objects.filter(makerspace=space)),
    )
