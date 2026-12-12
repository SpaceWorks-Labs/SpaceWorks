"""FLOW-STAFF 1.0.0 (decisions 1122/1123): the member-unit tree edited by staff, in every unit state."""

import pytest
from django.urls import reverse

from tests.accounts.account_factories import make_staff
from tests.parity_0120.o_b1.helpers import tree, units_space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _url(space, name, **kwargs):
    return reverse(name, kwargs={"makerspace_id": space.pk, **kwargs})


def test_member_unit_routes_by_unit_state():
    space, boss = units_space("fsu-state")
    api = authenticated_client(boss)
    south, kochi, north = tree(boss, space)
    patch = lambda unit, body: api.patch(_url(space, "admin-member-unit", pk=unit.pk), body, format="json")  # noqa: E731
    post = lambda name, unit, body=None: api.post(_url(space, name, pk=unit.pk), body or {}, format="json")  # noqa: E731

    assert patch(north, {"name": "Northern"}).status_code == 200  # active: edit allowed
    assert post("admin-member-unit-restore", north).status_code == 200  # active: restore is a no-op
    assert post("admin-member-unit-archive", south).status_code == 400  # active child blocks archiving
    assert post("admin-member-unit-archive", kochi).status_code == 200
    assert post("admin-member-unit-archive", south).status_code == 200
    assert post("admin-member-unit-archive", south).status_code == 200  # archived: archive is a no-op

    created = api.post(_url(space, "admin-member-units"), {"name": "Under south", "parent_id": south.pk}, format="json")
    assert created.status_code == 400  # archived parent takes no new units
    assert post("admin-member-unit-move", north, {"parent_id": south.pk}).status_code == 400  # nor a moved unit
    assert patch(south, {"name": "Southern"}).status_code == 200  # archived: its label may still be corrected
    assert post("admin-member-unit-restore", kochi).status_code == 400  # parent still archived
    assert post("admin-member-unit-restore", south).status_code == 200
    assert post("admin-member-unit-restore", kochi).status_code == 200
    assert api.post(_url(space, "admin-member-units"), {"name": "Fresh"}, format="json").status_code == 201
    assert post("admin-member-unit-move", north, {"parent_id": south.pk}).status_code == 200  # active: move allowed
    levels = _url(space, "admin-member-unit-levels")
    assert api.put(levels, {"levels": ["Region", "District"]}, format="json").status_code == 200
    assert api.put(levels, {"levels": ["Region"]}, format="json").status_code == 400  # a unit uses the level


def test_member_unit_routes_role_families_and_tenancy():
    space, boss = units_space("fsu-roles")
    _space_b, foreign_boss = units_space("fsu-foreign")
    _south, _kochi, north = tree(boss, space)
    # manage_members implies manage_member_units, so the refused family is a role without either.
    reader = make_staff(space, username="fsu-inventory", role_slug="inventory_manager", access_status="active")
    calls = [
        ("post", _url(space, "admin-member-units"), {"name": "Nope"}),
        ("patch", _url(space, "admin-member-unit", pk=north.pk), {"name": "Nope"}),
        ("post", _url(space, "admin-member-unit-move", pk=north.pk), {"parent_id": None}),
        ("post", _url(space, "admin-member-unit-archive", pk=north.pk), {}),
        ("post", _url(space, "admin-member-unit-restore", pk=north.pk), {}),
        ("put", _url(space, "admin-member-unit-levels"), {"levels": ["Region"]}),
    ]
    viewer, outsider = authenticated_client(reader), authenticated_client(foreign_boss)
    for method, path, body in calls:
        assert getattr(viewer, method)(path, body, format="json").status_code == 403, path
        assert getattr(outsider, method)(path, body, format="json").status_code == 404, path
    north.refresh_from_db()
    assert north.name == "North" and north.archived_at is None


def test_unit_assignment_and_scope_routes_by_unit_state_role_families_and_tenancy():
    from apps.makerspaces import member_units
    from apps.makerspaces.models import MakerspaceMembership
    from tests.parity_0120.o_b1.helpers import community_member

    space, boss = units_space("fsu-assign")
    _space_b, foreign_boss = units_space("fsu-assign-foreign")
    south, kochi, north = tree(boss, space)
    member = community_member(space, "fsu-assignee")
    staff = make_staff(space, username="fsu-scoped", role_slug="inventory_manager", access_status="active")
    staff_row = MakerspaceMembership.staff_tracks.get(user=staff, makerspace=space)
    api = authenticated_client(boss)
    assign = _url(space, "admin-membership-unit", membership_id=member.pk)
    scope = _url(space, "admin-staff-unit-scope", membership_id=staff_row.pk)
    for path in (assign, scope):
        assert api.put(path, {"unit_id": kochi.pk}, format="json").status_code == 200  # active unit
        assert api.put(path, {"unit_id": kochi.pk}, format="json").status_code == 200  # same unit: no change
        assert api.put(path, {"unit_id": 2147483647}, format="json").status_code == 400  # unknown unit
    member_units.archive_unit(boss, north)
    for path in (assign, scope):
        assert api.put(path, {"unit_id": north.pk}, format="json").status_code == 400  # archived: takes no new members
        assert api.put(path, {"unit_id": None}, format="json").status_code == 200  # lifting it is always allowed
    other_staff = authenticated_client(staff)
    outsider = authenticated_client(foreign_boss)
    for path in (assign, scope):
        assert other_staff.put(path, {"unit_id": kochi.pk}, format="json").status_code == 403
        assert outsider.put(path, {"unit_id": kochi.pk}, format="json").status_code == 404
