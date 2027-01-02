"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 2): member rows, MFA reset and org-derived authority."""

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import setup
from tests.admin_api.test_staff_roles_api import (  # noqa: F401  (fixtures + helpers)
    PASSWORD, client_for as reauth_client_for, keys, row_of, space as roles_space,
)
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db


def _post(client, name, pk, body=None):
    return client.post(reverse(name, kwargs={"pk": pk}), body or {}, format="json")


def _patch(client, name, pk, body):
    return client.patch(reverse(name, kwargs={"pk": pk}), body, format="json")


def test_member_row_routes_by_state():
    space, actor, client, foreign, (live, gone) = setup(False)
    MakerspaceMembership.objects.filter(pk=gone.pk).update(status="revoked")
    assert _post(client, "admin-membership-verify", live.pk).status_code == 200  # active: allowed
    assert _post(client, "admin-membership-unverify", live.pk).status_code == 200
    assert _patch(client, "admin-membership-capabilities", live.pk, {"can_refer": True}).status_code == 200
    assert _post(client, "admin-membership-verify", gone.pk).status_code == 400  # revoked: refused, typed
    assert _post(client, "admin-membership-unverify", gone.pk).status_code == 400
    assert _patch(client, "admin-membership-capabilities", gone.pk, {"can_refer": True}).status_code == 400
    assert _post(client, "admin-membership-revoke-m2", live.pk, {"reason": "fsm"}).status_code == 200
    assert _post(client, "admin-membership-revoke-m2", gone.pk, {"reason": "fsm"}).status_code == 200  # idempotent
    live.refresh_from_db()
    assert live.status == "revoked" and live.can_refer is False  # revocation clears delegations


def test_member_row_routes_role_families_and_tenancy():
    space, actor, client, foreign, (target, _other) = setup(False)
    can_refer_before = target.can_refer
    calls = [("post", "admin-membership-verify", {}), ("post", "admin-membership-unverify", {}),
             ("patch", "admin-membership-capabilities", {"can_refer": True}),
             ("post", "admin-membership-revoke-m2", {"reason": "fsm"})]
    for slug in ("machine_manager", "handover", "inventory_manager"):
        staff = make_staff(space, username=f"fsp-{slug}", password=PASSWORD, role_slug=slug, access_status="active")
        api = client_for(staff, space, False)
        for method, name, body in calls:
            response = getattr(api, method)(reverse(name, kwargs={"pk": target.pk}), body, format="json")
            assert response.status_code == 403, (slug, name)  # 593: staff standing, base action missing
    for method, name, body in calls:
        response = getattr(foreign, method)(reverse(name, kwargs={"pk": target.pk}), body, format="json")
        assert response.status_code == 404, name  # a foreign id is the same 404
    target.refresh_from_db()
    assert target.status == "active" and target.verified_at is None and target.can_refer is can_refer_before


def test_mfa_reset_by_staff_row_state_role_families_and_tenancy(roles_space):
    space = roles_space
    other = Makerspace.objects.create(name="FSP B", slug="fsp-b")
    manager = make_staff(space, username="fsp-mr-manager", password=PASSWORD)
    live = make_staff(space, username="fsp-mr-live", password=PASSWORD, role_slug="inventory_manager")
    gone = make_staff(space, username="fsp-mr-gone", password=PASSWORD, role_slug="inventory_manager")
    from apps.accounts.staff_account_lifecycle import revoke
    revoke(manager, space.pk, row_of(gone, space).pk, reason="fsp")

    def reset(api, row, target_space=space):
        return api.post(f"/api/v1/admin/makerspaces/{target_space.pk}/staff-roles/{row.pk}/mfa-reset",
                        {"reason": "Lost authenticator"}, format="json")

    inventory = reauth_client_for(make_staff(space, username="fsp-mr-inv", password=PASSWORD, role_slug="inventory_manager"))
    foreign = reauth_client_for(make_staff(other, username="fsp-mr-foreign", password=PASSWORD))
    assert reset(inventory, row_of(live, space)).status_code == 403  # staff of the space without the rule
    assert reset(foreign, row_of(live, space)).status_code == 404  # a foreign id is the same 404 as a missing one
    assert reset(foreign, row_of(live, space), other).status_code == 404
    api = reauth_client_for(manager)
    assert reset(api, row_of(live, space)).status_code == 200  # active: allowed
    refused = reset(api, row_of(gone, space))  # revoked: no longer staff here, so this space has no say over the account
    assert (refused.status_code, refused.data["code"]) == (403, "mfa_reset_not_allowed")


def test_org_derived_authority_is_gained_and_lost_at_once_and_never_native():
    from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership

    space = Makerspace.objects.create(name="FSP org", slug="fsp-org")
    user = User.objects.create_user(username="fsp-governor", password=PASSWORD)
    action = rbac.Action.MANAGE_EVENTS

    def web():
        return rbac.can(User.objects.get(pk=user.pk), action, space.pk)

    def native():
        actor = User.objects.get(pk=user.pk)
        actor.native_device_session = True
        return rbac.can(actor, action, space.pk)

    def link():
        return OrganizationMakerspace.objects.create(
            organization=organization, makerspace=space,
            relationship=OrganizationMakerspace.Relationship.AFFILIATE)

    organization = Organization.objects.create(name="Club", slug="fsp-club")
    membership = OrganizationMembership.objects.create(
        organization=organization, user=user, status=OrganizationMembership.Status.ACTIVE,
        granted_actions=[action])
    assert not web()  # governor of an unlinked organization: no authority here
    row = link()
    assert web() and not native()  # linking grants web authority, native never carries it
    row.delete()
    assert not web()  # unlinking removes it straight away
    link()
    assert web()
    OrganizationMembership.objects.filter(pk=membership.pk).update(status=OrganizationMembership.Status.SUSPENDED)
    assert not web()  # a suspended governor loses it at once
    OrganizationMembership.objects.filter(pk=membership.pk).update(status=OrganizationMembership.Status.ACTIVE)
    assert web()
    membership.delete()
    assert not web() and not rbac.has_any_org_authority(User.objects.get(pk=user.pk))  # governor removed
    Organization.objects.filter(pk=organization.pk).update(is_active=False)
    OrganizationMembership.objects.create(organization=organization, user=user, granted_actions=[action])
    assert not web()  # an inactive organization carries no authority
