"""Fail-closed organization, membership and additional-role resolution."""

import logging
from unittest.mock import Mock, patch

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db.models import QuerySet

from apps.accounts import rbac, rbac_organizations
from apps.accounts.models import User
from apps.accounts.rbac_memberships import _membership_is_space_manager, _scope_ids
from apps.accounts.rbac_roles import membership_roles
from apps.makerspaces.models import MembershipAdditionalRole
from apps.organizations.models import OrganizationMakerspace, OrganizationMembership
from tests.account_split.p1_helpers import staff
from tests.organizations.test_org_authority import grant, link, make_organization

from .ua1_helpers import community, person, space, staff_row

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("actor", [None, AnonymousUser()])
def test_organization_authority_refuses_unauthenticated_actors(actor):
    assert rbac.has_any_org_authority(actor) is False
    assert rbac_organizations._org_actions_for(actor, 1) == set()


def test_organization_scope_keeps_valid_grants_in_a_mixed_json_list():
    tenant = space("mut-final-org-grant-tenant")
    actor = person("mut-final-org-grant-person")
    organization = make_organization("mut-final-org-grant")
    action = rbac.Action.MANAGE_EVENTS
    link(organization, tenant, OrganizationMakerspace.Relationship.AFFILIATE)
    membership = grant(organization, actor, [action])
    # Introduce malformed historical JSON without going through current write hooks.
    updated = OrganizationMembership.objects.filter(pk=membership.pk).update(
        granted_actions=[action, {"malformed": True}, 7, "unknown_action", rbac.Action.MANAGE_STAFF],
    )
    assert updated == 1
    assert rbac.has_any_org_authority(actor) is True
    assert rbac.effective_actions(actor, tenant.pk) == {action}
    assert rbac.makerspaces_for_action(actor, action) == {tenant.pk}


def test_organization_scope_warns_once_if_given_a_non_list_projection(caplog):
    tenant = space("mut-final-org-malformed-tenant")
    actor = person("mut-final-org-malformed-person")
    queryset = Mock(spec=QuerySet)
    # PostgreSQL normally filters this shape out. Supply it at the projection
    # boundary to exercise the resolver's defensive check independently.
    queryset.filter.return_value.values_list.return_value = [({"manage_events": True}, tenant.pk)]

    caplog.clear()
    with (
        patch.object(rbac_organizations, "_organization_authority_memberships", return_value=queryset),
        caplog.at_level(logging.WARNING, logger="apps.accounts.rbac"),
    ):
        assert rbac.makerspaces_for_action(actor, rbac.Action.MANAGE_EVENTS) == set()
    assert caplog.record_tuples == [(
        "apps.accounts.rbac", logging.WARNING, "Ignoring malformed granted actions on an organization membership.",
    )]


def test_membership_scope_refuses_an_unsaved_actor_and_revoked_rows():
    assert _scope_ids(User(username="mut-final-unsaved-person")) == set()

    active, revoked = space("mut-final-scope-active"), space("mut-final-scope-revoked")
    actor = person("mut-final-scope-member")
    community(actor, active)
    community(actor, revoked, status="revoked")
    staff_row(actor, revoked, "inventory_manager", status="revoked")
    assert _scope_ids(actor) == {active.pk}
    assert rbac.effective_actions(actor, revoked.pk) == set()


def test_space_manager_identity_requires_a_valid_local_staff_manager_role():
    home, other = space("mut-final-manager-home"), space("mut-final-manager-other")
    actor, manager = staff(home, username="mut-final-space-manager", role="space_manager")
    inventory = staff_row(actor, other, "inventory_manager")
    member = community(actor, home)

    assert _membership_is_space_manager(manager) is True
    assert _membership_is_space_manager(inventory) is False
    assert _membership_is_space_manager(member) is False
    assert _membership_is_space_manager(None) is False
    assert rbac.is_space_manager_identity(actor, home.pk) is True
    assert rbac.is_space_manager_identity(actor, other.pk) is False

    manager.assigned_role = other.roles.get(slug="space_manager")
    assert _membership_is_space_manager(manager) is False


def test_membership_roles_return_an_empty_list_for_an_invalid_context():
    assert membership_roles(None) == []


def test_membership_roles_recheck_tenant_and_combinability_in_role_projection():
    home, other = space("mut-final-combined-home"), space("mut-final-combined-other")
    actor = person("mut-final-combined-staff")
    membership = staff_row(actor, home, "handover", extra=("booking_manager", "inventory_manager"))
    primary = membership.assigned_role
    booking_role = home.roles.get(slug="booking_manager")
    inventory_role = home.roles.get(slug="inventory_manager")
    valid_links = [MembershipAdditionalRole(role=role) for role in (booking_role, inventory_role)]
    foreign_link = MembershipAdditionalRole(role=other.roles.get(slug="event_manager"))
    noncombinable_link = MembershipAdditionalRole(role=home.roles.get(slug="space_manager"))

    # Validation and projection read the related manager separately. Keep the
    # real validator, then supply invalid links only on the second read.
    with patch.object(type(membership.additional_roles), "all", side_effect=[
        valid_links, [foreign_link, *valid_links, noncombinable_link],
    ]):
        assert membership_roles(membership) == [primary, inventory_role, booking_role]
