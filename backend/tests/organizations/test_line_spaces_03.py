"""Organization governance validation, projection, and API contract regressions."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.organizations import authority_notices, governance, services_invitations
from apps.organizations.admin_memberships import OrganizationMembershipForm
from apps.organizations.models import Organization, OrganizationInvitation, OrganizationMakerspace, OrganizationMembership
from tests.r2_superadmin_local.helpers import api, space, superadmin

from .test_governance_invitations import setup_manager
from .test_self_creation import account

pytestmark = pytest.mark.django_db


def test_admin_form_rejects_organization_grants_that_rbac_would_drop():
    organization = Organization.objects.create(name="Org", slug="org-grants")
    member = account("form-target")
    form = OrganizationMembershipForm(data={
        "organization": organization.pk, "user": member.pk, "status": "active",
        "granted_actions": '["view_shop"]', "governance_actions": "[]",
    })
    assert not form.is_valid()
    assert [str(error.message) for error in form.errors.as_data()["granted_actions"]] == [
        "This action cannot be granted through an organization.",
    ]
    assert not OrganizationMembership.objects.filter(organization=organization).exists()


@pytest.mark.parametrize("allow_any_recipient", [True, False])
def test_addressed_invitation_can_require_its_verified_recipient(settings, allow_any_recipient):
    # line-spaces-03-r2 R2-F1: binding is the default; the setting is an explicit opt-out.
    settings.ORGANIZATION_INVITATION_ALLOW_ANY_RECIPIENT = allow_any_recipient
    bind_email = not allow_any_recipient
    org, actor = setup_manager()
    recipient = account("addressed-recipient")
    stranger = account("forwarded-recipient")
    invitation, token = services_invitations.create_invitation(
        org, actor=actor, invitee_email=recipient.email,
        governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE], granted_actions=[],
    )
    url = reverse("auth-organization-invitation-redeem")
    response = api(stranger).post(url, {"token": token}, format="json")
    if bind_email:
        assert (response.status_code, response.data["code"]) == (403, "permission_denied")
        assert OrganizationInvitation.objects.get(pk=invitation.pk).redeemed_at is None
        assert not OrganizationMembership.objects.filter(organization=org, user=stranger).exists()
        matched = api(recipient).post(url, {"token": token}, format="json")
        assert matched.status_code == 200
        assert OrganizationMembership.objects.filter(organization=org, user=recipient).exists()
    else:
        assert response.status_code == 200


def test_leave_projection_does_not_count_an_inactive_successor():
    organization = Organization.objects.create(name="Org", slug="org-successor")
    actor = account("leave-governor")
    successor = account("leave-inactive")
    for member in (actor, successor):
        OrganizationMembership.objects.create(organization=organization, user=member,
                                              governance_actions=[governance.MANAGE_ORGANIZATION_MEMBERS])
    type(successor).objects.filter(pk=successor.pk).update(is_active=False)
    response = api(actor).get(reverse("member-organization-leave", kwargs={"pk": organization.pk}))
    assert response.status_code == 200
    assert (response.data["allowed_actions"], response.data["reason"]) == ([], "sole_owner")


def test_creation_policy_reloads_do_not_throttle_later_creation(settings):
    settings.ORGANIZATION_SELF_CREATION_ENABLED = True
    cache.clear()
    client = APIClient()
    client.force_authenticate(account("creation-reloads"))
    url = reverse("auth-organizations-self-service")
    for _ in range(11):
        assert client.get(url).status_code == 200
    response = client.post(url, {"slug": "new-org", "name": "New Org"}, format="json")
    assert response.status_code == 201


def test_invitation_redeem_schema_includes_the_nested_user_payload():
    schema = SchemaGenerator().get_schema(public=True)
    assert "user" in schema["components"]["schemas"]["OrganizationInvitationRedeemed"]["properties"]


def test_declined_org_with_artwork_keeps_its_slug_and_returns_conflict(settings):
    settings.ORGANIZATION_SELF_CREATION_ENABLED = True
    old = Organization.objects.create(name="Old", slug="held-artwork", is_active=False, review_status="declined",
                                      logo_key="organization/old/logo.png")
    Organization.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(days=31))
    client = APIClient()
    client.force_authenticate(account("reclaim-artwork"))
    response = client.post(reverse("auth-organizations-self-service"),
                           {"slug": old.slug, "name": "New"}, format="json")
    assert (response.status_code, response.data["code"]) == (409, "organization_conflict")
    assert Organization.objects.get(pk=old.pk).logo_key == old.logo_key


def test_platform_creation_can_release_unreferenced_expired_hold_with_audit():
    old = Organization.objects.create(name="Old", slug="expired-hold", is_active=False, review_status="declined")
    Organization.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(days=31))
    response = api(superadmin()).post(reverse("admin-organization-list"),
                                     {"name": "Replacement", "slug": old.slug}, format="json")
    assert response.status_code == 201
    assert response.data["id"] != old.pk
    assert AuditLog.objects.filter(action="organization.deleted", target_id=str(old.pk)).exists()


def test_link_fanout_loads_governors_once_and_avoids_queries_per_governor():
    organization = Organization.objects.create(name="Org", slug="org-fanout")
    governor = account("summary-governor")
    OrganizationMembership.objects.create(organization=organization, user=governor,
                                          governance_actions=[governance.MANAGE_ORGANIZATION_MEMBERS])
    for n in range(30):
        OrganizationMembership.objects.create(organization=organization, user=account(f"delegate-{n}"),
                                              granted_actions=["view_inventory"])
    with CaptureQueriesContext(connection) as queries:
        assert [row.pk for row in authority_notices.governors(organization)] == [governor.pk]
    assert len(queries) == 1

    link = OrganizationMakerspace(organization=organization, makerspace=space("fanout-lab"), relationship="manager")
    with patch.object(authority_notices, "governors", wraps=authority_notices.governors) as load:
        with patch.object(authority_notices, "optional"):
            authority_notices.link_notice(link, loss=False)
    assert load.call_count == 1
