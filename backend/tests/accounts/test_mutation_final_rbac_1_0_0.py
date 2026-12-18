"""Boundary cases for shared RBAC and organization grant resolution."""

import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.accounts import rbac, rbac_actions
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace
from apps.organizations.models import OrganizationMembership
from tests.organizations.test_org_authority import grant, make_organization

from .ua1_helpers import person, platform, space, staff_row

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("makerspace_id", [0, -1, True, "5"])
def test_scheduled_work_rejects_invalid_makerspace_ids(makerspace_id):
    with pytest.raises(ValueError) as error:
        rbac.scope_for_scheduled_work(Makerspace.objects.all(), makerspace_id=makerspace_id, field="pk")
    assert str(error.value) == "Scheduled work requires a persisted makerspace id."


@pytest.mark.parametrize("makerspace_id", [1, 2])
def test_scheduled_work_accepts_first_positive_ids(makerspace_id):
    rows = rbac.scope_for_scheduled_work(Makerspace.objects.none(), makerspace_id=makerspace_id, field="pk")
    assert list(rows.values_list("pk", flat=True)) == []


def test_visibility_or_action_returns_original_queryset_for_all_action_scope():
    home, other = space("mut-final-scope-home"), space("mut-final-scope-other")
    actor = person("mut-final-scope-staff")
    staff_row(actor, home, "inventory_manager")
    action = rbac.Action.EDIT_INVENTORY
    queryset = Makerspace.objects.filter(pk__in=[home.pk, other.pk]).order_by("pk")
    assert rbac.resolve_scope(actor) == {home.pk}

    # Exercise the union's ALL branch independently of the actor's local scope.
    with patch.object(rbac, "makerspaces_for_action", autospec=True, return_value=rbac.ALL) as action_scope:
        rows = rbac.scope_by_visibility_or_action(actor, action, queryset, field="pk")
    action_scope.assert_called_once_with(actor, action)
    assert rows is queryset
    assert list(rows.values_list("pk", flat=True)) == [home.pk, other.pk]


@pytest.mark.parametrize(("is_superuser", "role"), [
    (True, User.Role.REQUESTER),
    (False, User.Role.SUPERADMIN),
], ids=["flag-only", "role-only"])
def test_each_superadmin_marker_independently_grants_global_rbac(is_superuser, role):
    tenant = space("mut-final-core-platform-space")
    actor = platform("mut-final-core-platform")
    actor.is_superuser, actor.role = is_superuser, role

    assert rbac.effective_actions(actor, tenant.pk) == set(rbac.ROLE_GRANTABLE_ACTIONS)
    assert rbac.is_space_manager_identity(actor, tenant.pk) is True
    assert rbac.can(actor, rbac.Action.TRANSFER_STOCK, tenant.pk) is True


@pytest.mark.parametrize(("actions", "expected"), [
    pytest.param(set(rbac.HANDOUT_ACTIONS), True, id="full-bundle"),
    pytest.param({rbac.Action.ISSUE_REQUEST}, True, id="mutation-only-subset"),
    pytest.param({rbac.Action.VIEW_INVENTORY}, False, id="read-only-subset"),
    pytest.param({rbac.Action.ISSUE_REQUEST, rbac.Action.EDIT_INVENTORY}, False, id="outside-bundle"),
    pytest.param(set(), False, id="empty"),
])
def test_handout_only_requires_a_handout_mutation_and_no_outside_actions(actions, expected):
    actor = User(username="mut-final-handover")
    with patch.object(rbac, "effective_actions", autospec=True, return_value=actions):
        assert rbac.is_handout_only(actor, 1) is expected


def test_organization_actions_refuse_missing_and_suspended_memberships():
    organization = make_organization("mut-final-suspended-grant")
    actor = person("mut-final-suspended-delegate")
    membership = grant(
        organization, actor, [rbac.Action.MANAGE_EVENTS], status=OrganizationMembership.Status.SUSPENDED,
    )

    assert rbac_actions.actions_for_organization_membership(None) == set()
    assert rbac_actions.actions_for_organization_membership(membership) == set()


def test_organization_actions_default_missing_membership_status_to_active():
    membership = SimpleNamespace(
        organization=SimpleNamespace(is_active=True), granted_actions=[rbac.Action.MANAGE_EVENTS],
    )
    assert rbac_actions.actions_for_organization_membership(membership) == {rbac.Action.MANAGE_EVENTS}


@pytest.mark.parametrize("organization", [
    pytest.param(SimpleNamespace(is_active=False), id="inactive"),
    pytest.param(SimpleNamespace(), id="missing-active-flag"),
    pytest.param(None, id="missing-organization"),
])
def test_organization_actions_require_an_active_organization(organization):
    membership = SimpleNamespace(status="active", organization=organization, granted_actions=[rbac.Action.MANAGE_EVENTS])
    assert rbac_actions.actions_for_organization_membership(membership) == set()


def test_organization_actions_warn_once_for_malformed_grants(caplog):
    membership = SimpleNamespace(
        status="active", organization=SimpleNamespace(is_active=True), granted_actions={"manage_events": True},
    )
    with caplog.at_level(logging.WARNING, logger="apps.accounts.rbac"):
        assert rbac_actions.actions_for_organization_membership(membership) == set()
    assert caplog.record_tuples == [(
        "apps.accounts.rbac", logging.WARNING, "Ignoring malformed granted actions on an organization membership.",
    )]


def test_organization_actions_keep_only_grantable_strings():
    membership = SimpleNamespace(
        status="active", organization=SimpleNamespace(is_active=True),
        granted_actions=[{}, rbac.Action.MANAGE_EVENTS, rbac.Action.MANAGE_STAFF, "unknown_action"],
    )
    assert rbac_actions.actions_for_organization_membership(membership) == {rbac.Action.MANAGE_EVENTS}
