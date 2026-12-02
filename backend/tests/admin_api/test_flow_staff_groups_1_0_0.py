"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): grouping values and plan units edited by staff."""

import pytest
from django.urls import reverse

from apps.makerspaces import member_units
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, setup
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff groups 19!"


def _url(name, **kwargs):
    return reverse(name, kwargs=kwargs)


def _staff_clients(space, tag, *slugs):
    return [client_for(make_staff(space, username=f"fsg-{tag}-{slug}", password=PASSWORD, role_slug=slug,
                                  access_status="active"), space, False) for slug in slugs]


def _values(client, space):
    """A tree dimension with a parent value (has children), its child leaf, and an archived leaf."""
    dim = client.post(_url("admin-grouping-dimensions", makerspace_id=space.pk), {"name": "Region", "kind": "tree"},
                      format="json").data["id"]
    make = lambda body: client.post(_url("admin-grouping-value-create", makerspace_id=space.pk, pk=dim), body,  # noqa: E731
                                    format="json").data["id"]
    parent = make({"name": "South"})
    leaf = make({"name": "Kochi", "parent_id": parent})
    retired = make({"name": "Retired"})
    assert client.post(_url("admin-grouping-value-archive", makerspace_id=space.pk, pk=retired)).status_code == 200
    return dim, parent, leaf, retired


def test_grouping_scope_and_member_values_by_value_state():
    space, actor, client, foreign, (member, _other) = setup(False)
    staff = MakerspaceMembership.staff_tracks.get(
        user=make_staff(space, username="fsg-scoped", role_slug="inventory_manager", access_status="active"),
        makerspace=space)
    dim, parent, leaf, retired = _values(client, space)
    scope = _url("admin-staff-grouping-scope", makerspace_id=space.pk, membership_id=staff.pk)
    groups = _url("admin-membership-groupings", makerspace_id=space.pk, membership_id=member.pk)
    assert client.put(scope, {"value_ids": [leaf]}, format="json").status_code == 200  # live leaf
    assert client.put(scope, {"value_ids": [leaf]}, format="json").status_code == 200  # same set: no change
    assert client.put(scope, {"value_ids": [parent]}, format="json").status_code == 200  # a value with children
    assert client.put(scope, {"value_ids": [retired]}, format="json").status_code == 400  # archived
    assert client.put(scope, {"value_ids": [2147483647]}, format="json").status_code == 400  # unknown
    assert client.put(scope, {"value_ids": []}, format="json").status_code == 200  # lifting is always allowed
    assert client.put(groups, {"values": {str(dim): leaf}}, format="json").status_code == 200
    assert client.put(groups, {"values": {str(dim): parent}}, format="json").status_code == 200
    assert client.put(groups, {"values": {str(dim): retired}}, format="json").status_code == 400  # archived
    assert client.put(groups, {"values": {str(dim): None}}, format="json").status_code == 200  # cleared


def test_grouping_scope_and_member_values_role_families_and_tenancy():
    space, actor, client, foreign, (member, _other) = setup(False)
    staff = MakerspaceMembership.staff_tracks.get(
        user=make_staff(space, username="fsg-scoped2", role_slug="inventory_manager", access_status="active"),
        makerspace=space)
    dim, parent, leaf, _retired = _values(client, space)
    calls = [
        (_url("admin-staff-grouping-scope", makerspace_id=space.pk, membership_id=staff.pk), {"value_ids": [leaf]}),
        (_url("admin-membership-groupings", makerspace_id=space.pk, membership_id=member.pk),
         {"values": {str(dim): leaf}}),
    ]
    for api in _staff_clients(space, "g", "machine_manager", "inventory_manager"):
        for path, body in calls:
            assert api.put(path, body, format="json").status_code == 403, path
    for path, body in calls:
        assert foreign.put(path, body, format="json").status_code == 404, path
    assert not model("StaffGroupingScope", "groupings").objects.filter(membership=staff).exists()
    assert not model("MembershipGroupingValue", "groupings").objects.filter(membership=member).exists()


def test_plan_units_by_unit_state_role_families_and_tenancy():
    space, actor, client, foreign, _members = setup(False)
    plan = client.post(_url("admin-membership-plans", makerspace_id=space.pk),
                       {"name": "FSG plan", "slug": "fsg-plan", "interval": "monthly", "amount": "0.000",
                        "currency": "inr"}, format="json").data["id"]
    live = member_units.create_unit(actor, space, name="Live unit")
    gone = member_units.create_unit(actor, space, name="Gone unit")
    member_units.archive_unit(actor, gone)
    path = _url("admin-plan-units", makerspace_id=space.pk, plan_id=plan)
    assert client.put(path, {"unit_ids": [live.pk]}, format="json").status_code == 200  # active unit
    assert client.put(path, {"unit_ids": [live.pk]}, format="json").status_code == 200  # same set: no change
    assert client.put(path, {"unit_ids": [gone.pk]}, format="json").status_code == 400  # archived unit
    assert client.put(path, {"unit_ids": [2147483647]}, format="json").status_code == 400  # unknown unit
    for api in _staff_clients(space, "p", "machine_manager", "inventory_manager"):
        assert api.put(path, {"unit_ids": []}, format="json").status_code == 403
    assert foreign.put(path, {"unit_ids": []}, format="json").status_code == 404
    assert client.get(path).data["unit_ids"] == [live.pk]  # the refused calls changed nothing
    assert client.put(path, {"unit_ids": []}, format="json").status_code == 200  # lifting is always allowed
