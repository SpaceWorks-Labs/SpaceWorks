"""FLOW-MEMBER (decision 1139): dimensions, values, member placements and staff scopes edited in each state.

A rename or restore may never leave two live siblings with the same name (create already refuses it); a scoped
actor can only place members inside their own scope and can never change scopes; foreign ids are 404.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.groupings.models import GroupingDimension, GroupingValue, MembershipGroupingValue, StaffGroupingScope
from tests.accounts.account_factories import make_staff
from tests.groupings.test_groupings_scope import World, world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def _u(name, world, **kw):  # noqa: F811
    return reverse(name, kwargs={"makerspace_id": world.space.pk, **kw})


def test_dimension_rename_to_a_live_twins_name_is_400_and_restore_into_a_taken_name_is_400(world):  # noqa: F811
    client = authenticated_client(world.admin)
    url = _u("admin-grouping-dimension", world, pk=world.level.pk)
    taken = client.patch(url, {"name": "region"}, format="json")  # case-insensitive twin of "Region"
    assert taken.status_code == 400 and str(taken.data["code"]) == "grouping_name_taken"
    assert GroupingDimension.objects.get(pk=world.level.pk).name == "Level"
    ok = client.patch(url, {"name": "Seniority"}, format="json")
    assert ok.status_code == 200 and AuditLog.objects.filter(action="grouping.dimension_updated").count() == 1
    assert client.post(_u("admin-grouping-dimension-archive", world, pk=world.level.pk)).status_code == 200
    assert client.patch(url, {"name": "Seniority 2"}, format="json").status_code == 200  # archived may be renamed
    twin = client.post(_u("admin-grouping-dimensions", world), {"name": "Seniority 2"}, format="json")
    assert twin.status_code == 201  # the name is free while the other one is archived
    refused = client.post(_u("admin-grouping-dimension-restore", world, pk=world.level.pk))
    assert refused.status_code == 400 and str(refused.data["code"]) == "grouping_name_taken"
    assert GroupingDimension.objects.get(pk=world.level.pk).archived_at is not None


def test_value_rename_to_a_live_sibling_is_400_a_cousin_name_is_allowed_and_restore_checks_the_name(world):  # noqa: F811
    client = authenticated_client(world.admin)
    url = _u("admin-grouping-value", world, pk=world.expert.pk)
    taken = client.patch(url, {"name": "NOVICE"}, format="json")
    assert taken.status_code == 400 and str(taken.data["code"]) == "grouping_name_taken"
    assert GroupingValue.objects.get(pk=world.expert.pk).name == "Expert"
    assert client.patch(_u("admin-grouping-value", world, pk=world.kochi.pk), {"name": "Novice"},
                        format="json").status_code == 200  # another dimension and parent: not a sibling
    assert client.post(_u("admin-grouping-value-archive", world, pk=world.expert.pk)).status_code == 200
    again = client.post(_u("admin-grouping-value-create", world, pk=world.level.pk), {"name": "Expert"}, format="json")
    assert again.status_code == 201
    refused = client.post(_u("admin-grouping-value-restore", world, pk=world.expert.pk))
    assert refused.status_code == 400 and str(refused.data["code"]) == "grouping_name_taken"


def test_value_and_dimension_patch_roles_and_tenancy(world):  # noqa: F811
    reader = authenticated_client(make_staff(world.space, username="fm-grp-edit-reader", role_slug="inventory_manager"))
    assert reader.patch(_u("admin-grouping-value", world, pk=world.novice.pk), {"name": "x"}, format="json").status_code == 403
    assert reader.patch(_u("admin-grouping-dimension", world, pk=world.level.pk), {"name": "x"}, format="json").status_code == 403
    outsider = authenticated_client(make_staff(world.other, username="fm-grp-edit-outsider"))
    other_url = reverse("admin-grouping-value", kwargs={"makerspace_id": world.other.pk, "pk": world.novice.pk})
    assert outsider.patch(other_url, {"name": "x"}, format="json").status_code == 404
    assert APIClient().patch(other_url, {"name": "x"}, format="json").status_code == 401
    assert GroupingValue.objects.get(pk=world.novice.pk).name == "Novice"


def test_member_placement_set_clear_archived_and_scoped_bounds(world):  # noqa: F811
    admin = authenticated_client(world.admin)
    row = world.members["none"]
    url = _u("admin-membership-groupings", world, membership_id=row.pk)
    put = admin.put(url, {"values": {str(world.level.pk): world.novice.pk}}, format="json")
    assert put.status_code == 200 and MembershipGroupingValue.objects.filter(membership=row).count() == 1
    assert AuditLog.objects.filter(action="membership.grouping_changed", makerspace=world.space).exists()
    cleared = admin.put(url, {"values": {str(world.level.pk): None}}, format="json")
    assert cleared.status_code == 200 and not MembershipGroupingValue.objects.filter(membership=row).exists()
    GroupingValue.objects.filter(pk=world.expert.pk).update(archived_at=timezone.now())
    archived = admin.put(url, {"values": {str(world.level.pk): world.expert.pk}}, format="json")
    assert archived.status_code == 400
    world.scope_lead(world.north)
    lead = authenticated_client(world.lead)
    out_of_scope = lead.put(_u("admin-membership-groupings", world, membership_id=world.members["kochi_novice"].pk),
                            {"values": {str(world.level.pk): world.novice.pk}}, format="json")
    assert out_of_scope.status_code == 404  # an out-of-scope member is concealed
    outside_value = lead.put(_u("admin-membership-groupings", world, membership_id=world.members["north_novice"].pk),
                             {"values": {str(world.region.pk): world.south.pk}}, format="json")
    assert outside_value.status_code == 400 and str(outside_value.data["code"]) == "grouping_scope_forbids"


def test_staff_scope_put_set_lift_refuse_inactive_values_and_a_scoped_actor_cannot_change_scopes(world):  # noqa: F811
    admin = authenticated_client(world.admin)
    url = _u("admin-staff-grouping-scope", world, membership_id=world.lead_row.pk)
    assert admin.put(url, {"value_ids": [world.north.pk]}, format="json").status_code == 200
    assert StaffGroupingScope.objects.filter(membership=world.lead_row).count() == 1
    same = admin.put(url, {"value_ids": [world.north.pk]}, format="json")
    assert same.status_code == 200 and AuditLog.objects.filter(action="staff.grouping_scope_changed").count() == 1
    foreign = admin.put(url, {"value_ids": [987654]}, format="json")
    assert foreign.status_code == 400 and str(foreign.data["code"]) == "grouping_value_missing"
    lead = authenticated_client(world.lead)
    assert lead.put(url, {"value_ids": []}, format="json").status_code == 403  # a scoped actor never edits scopes
    assert StaffGroupingScope.objects.filter(membership=world.lead_row).count() == 1
    assert admin.put(url, {"value_ids": []}, format="json").status_code == 200
    assert not StaffGroupingScope.objects.filter(membership=world.lead_row).exists()
    member_row = world.members["none"]  # a plain member is not staff: concealed as a missing staff row
    assert admin.put(_u("admin-staff-grouping-scope", world, membership_id=member_row.pk), {"value_ids": []},
                     format="json").status_code == 404
    assert APIClient().put(url, {"value_ids": []}, format="json").status_code == 401
