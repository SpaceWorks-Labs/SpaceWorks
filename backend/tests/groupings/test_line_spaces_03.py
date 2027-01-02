"""Regression coverage for grouping policy references, scope and listing facts."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.groupings import eligibility, purge
from apps.groupings.models import SmartGroup, StaffGroupingScope
from apps.groupings.models_eligibility import EligibilityPolicy
from apps.groupings.smart_services import SmartGroupInUse
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, StaffUnitScope
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.groupings.test_groupings_scope import world  # noqa: F401
from tests.makerspaces.l4_helpers import features_on
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_purge_preview_lists_eligibility_dependencies_and_purge_refuses_them(world):
    group = SmartGroup.objects.create(makerspace=world.space, name="Members", definition={
        "field": "status", "op": "in", "value": ["active"],
    })
    policy = EligibilityPolicy.objects.create(makerspace=world.space, area="booking",
        rule={"audience": "smart_group", "smart_group_id": group.pk})
    assert purge.preview(world.space)["eligibility_rules_using_smart_groups"] == 1
    with pytest.raises(SmartGroupInUse) as exc:
        purge.module_delete(world.space)
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "smart_group_in_use")
    assert SmartGroup.objects.filter(pk=group.pk).exists()
    assert EligibilityPolicy.objects.filter(pk=policy.pk).exists()


@pytest.mark.parametrize("item_key", [5, [], {"key": "item:1"}])
def test_non_text_item_keys_cannot_clear_or_write_an_eligibility_rule(world, item_key):
    url = reverse("admin-eligibility-area", kwargs={"makerspace_id": world.space.pk, "area": "loan"})
    response = authenticated_client(world.admin).put(
        url, {"item_key": item_key, "rule": {"audience": "members"}}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "eligibility_invalid")
    assert not EligibilityPolicy.objects.filter(makerspace=world.space, area="loan").exists()


def test_plan_overrides_do_not_load_private_facts_or_query_per_row(world, monkeypatch):
    from apps.groupings import smart_facts

    def fail(*args):
        pytest.fail("A plan rule does not need join-form answers or birth dates.")

    monkeypatch.setattr(smart_facts, "answer_and_age_facts", fail)
    member = world.members["north_novice"].user
    rule = {"audience": "plans", "plan_ids": [1234]}
    area = "public_inventory"
    EligibilityPolicy.objects.create(makerspace=world.space, area=area, item_key="product:1", rule=rule)
    with CaptureQueriesContext(connection) as few:
        assert eligibility.denied_item_ids(member, world.space, area) == [1]
    EligibilityPolicy.objects.bulk_create([
        EligibilityPolicy(makerspace=world.space, area=area, item_key=f"product:{n}", rule=rule)
        for n in range(2, 51)
    ])
    with CaptureQueriesContext(connection) as many:
        assert sorted(eligibility.denied_item_ids(member, world.space, area)) == list(range(1, 51))
    assert len(many) == len(few)


def test_unrelated_org_grant_cannot_lift_unit_scope_for_grouping_scope_edit(world):
    space = world.space
    features_on(space, "units", "unit_scoped_staff")
    unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="NORTH", path="/NORTH/")
    manager = MakerspaceMembership.staff_tracks.get(makerspace=space, user=world.admin)
    StaffUnitScope.objects.create(makerspace=space, membership=manager, unit=unit)
    organization = Organization.objects.create(name="Inventory org", slug="inventory-org")
    OrganizationMakerspace.objects.create(makerspace=space, organization=organization, relationship="manager")
    OrganizationMembership.objects.create(organization=organization, user=world.admin, granted_actions=["view_inventory"])
    scope_id = StaffGroupingScope.objects.create(
        makerspace=space, membership=world.lead_row, value=world.north).pk
    url = reverse("admin-staff-grouping-scope", kwargs={
        "makerspace_id": space.pk, "membership_id": world.lead_row.pk,
    })
    response = authenticated_client(world.admin).put(url, {"value_ids": []}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "unit_scope_forbids")
    assert StaffGroupingScope.objects.filter(pk=scope_id).exists()
