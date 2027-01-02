"""RECOVER-MEMBER (decision 1217): the staff-roles detail PATCH and revoke POST, exact refusals per row state and caller.

`tests/admin_api/test_flow_staff_matrix_1_0_0.py` proves the same cells with status codes only. These add the typed
messages, the role families that are not staff (a community member, anonymous) with exact codes, and that nothing moved.
"""
import pytest
from rest_framework.test import APIClient

from tests.accounts.account_factories import make_staff
from tests.admin_api.test_staff_roles_api import PASSWORD, client_for, keys, member, row_of, space  # noqa: F401

pytestmark = pytest.mark.django_db


def _paths(space, row):
    base = f"/api/v1/admin/makerspaces/{space.pk}/staff-roles/{row.pk}/"
    return base, base + "revoke/"


def test_detail_patch_and_revoke_by_staff_row_state_have_exact_answers(space):  # noqa: F811
    manager = make_staff(space, username="rm-sr-manager", password=PASSWORD)
    target = make_staff(space, username="rm-sr-tech", password=PASSWORD, role_slug="inventory_manager")
    api, row = client_for(manager), row_of(target, space)
    detail, revoke = _paths(space, row)
    changed = api.patch(detail, {"roles": ["handover"]}, format="json")  # active: allowed
    assert changed.status_code == 200 and changed.data["status"] == "active"
    assert row_of(target, space).assigned_role.slug == "handover"
    revoked = api.post(revoke, {"reason": "rm"}, format="json")  # active: allowed
    assert revoked.status_code == 200 and revoked.data["status"] == "revoked"
    again = api.post(revoke, {"reason": "rm"}, format="json")  # revoked: refused
    assert again.status_code == 400 and "This staff row is already revoked." in str(again.data["detail"])
    patched = api.patch(detail, {"roles": ["inventory_manager"]}, format="json")  # revoked: refused
    assert patched.status_code == 400 and "Restore this staff row before changing it." in str(patched.data["detail"])
    after = row_of(target, space)
    assert after.status == "revoked" and after.assigned_role.slug == "handover"


def test_detail_patch_and_revoke_refuse_a_community_member_403_and_anonymous_401_and_move_nothing(space):  # noqa: F811
    make_staff(space, username="rm-sr-roles-manager", password=PASSWORD)
    target = make_staff(space, username="rm-sr-roles-tech", password=PASSWORD, role_slug="inventory_manager")
    row = row_of(target, space)
    detail, revoke = _paths(space, row)
    community = client_for(member(space, "rm-sr-community"))
    for api, expected in ((community, 403), (APIClient(), 401)):
        assert api.patch(detail, {"roles": ["handover"]}, format="json").status_code == expected
        assert api.post(revoke, {"reason": "rm"}, format="json").status_code == expected
    after = row_of(target, space)
    assert after.status == "active" and after.assigned_role.slug == "inventory_manager"
