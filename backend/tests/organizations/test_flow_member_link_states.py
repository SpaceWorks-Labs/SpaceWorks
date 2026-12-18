"""FLOW-MEMBER (decision 1139): removing an organization link while org-derived authority is live.

Org authority is resolved from the link at query time, so deleting the link ends it at once; the person's
organization membership and the audit trail stay. A foreign organization or makerspace id and a missing link
are the same 404; only a recently re-authenticated superadmin may delete.
"""
import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.organizations.models import OrganizationMakerspace, OrganizationMembership
from tests.organizations.test_org_authority import grant, link, make_makerspace, make_organization, make_user
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db


def _world(slug):
    organization = make_organization(slug)
    space = make_makerspace(f"{slug}-space")
    row = link(organization, space, OrganizationMakerspace.Relationship.OWNER)
    person = make_user(f"{slug}-person")
    membership = grant(organization, person, [rbac.Action.EDIT_INVENTORY])
    admin = make_user(f"{slug}-root", is_superuser=True)
    return organization, space, row, person, membership, admin


def _delete(client, organization, space):
    return client.delete(reverse("admin-organization-link-delete",
                                 kwargs={"pk": organization.pk, "makerspace_id": space.pk}))


def test_deleting_the_link_ends_org_authority_at_once_and_keeps_membership_and_audit():
    organization, space, row, person, membership, admin = _world("fm-link-live")
    assert rbac.can(person, rbac.Action.EDIT_INVENTORY, space.pk)
    client = bearer_client(admin, recent=True)
    assert _delete(client, organization, space).status_code == 204
    assert not OrganizationMakerspace.objects.filter(pk=row.pk).exists()
    assert not rbac.can(person, rbac.Action.EDIT_INVENTORY, space.pk)
    assert rbac.makerspaces_for_action(person, rbac.Action.EDIT_INVENTORY) == set()
    assert OrganizationMembership.objects.filter(pk=membership.pk, status="active").exists()
    assert AuditLog.objects.filter(action="organization.link_deleted", makerspace=space).count() == 1
    assert _delete(client, organization, space).status_code == 404  # the second delete finds no link


def test_delete_needs_recent_reauthentication_and_a_superadmin_and_changes_nothing_otherwise():
    organization, space, row, person, _membership, admin = _world("fm-link-gates")
    stale = _delete(bearer_client(admin, recent=False), organization, space)
    assert stale.status_code == 403 and stale.json()["code"] == "recent_reauth_required"
    assert _delete(bearer_client(person, recent=True), organization, space).status_code == 403
    assert OrganizationMakerspace.objects.filter(pk=row.pk).exists()
    assert rbac.can(person, rbac.Action.EDIT_INVENTORY, space.pk)
    assert AuditLog.objects.filter(action="organization.link_deleted").count() == 0


def test_a_link_that_does_not_exist_for_this_pair_is_404_and_leaves_the_real_link_alone():
    organization, space, row, person, _membership, admin = _world("fm-link-pair")
    elsewhere = make_makerspace("fm-link-pair-elsewhere")
    client = bearer_client(admin, recent=True)
    assert _delete(client, organization, elsewhere).status_code == 404
    other_org = make_organization("fm-link-pair-other")
    assert _delete(client, other_org, space).status_code == 404
    assert OrganizationMakerspace.objects.filter(pk=row.pk).exists()
    assert rbac.can(person, rbac.Action.EDIT_INVENTORY, space.pk)
