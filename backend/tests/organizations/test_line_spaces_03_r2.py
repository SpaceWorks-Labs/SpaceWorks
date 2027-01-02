"""Round 2 of line-spaces-03: addressed invitations, declined-slug release, legacy grant edits."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.organizations import governance, services_invitations, services_review
from apps.organizations.admin_memberships import OrganizationMembershipForm
from apps.organizations.models import Organization, OrganizationInvitation, OrganizationMembership
from apps.organizations.models_review import OrganizationReview
from tests.r2_superadmin_local.helpers import api, superadmin

from .test_governance_invitations import setup_manager
from .test_self_creation import account

pytestmark = pytest.mark.django_db
REDEEM = "auth-organization-invitation-redeem"


def _addressed(org, actor, email):
    return services_invitations.create_invitation(
        org, actor=actor, invitee_email=email,
        governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE], granted_actions=[],
    )


def test_addressed_invitation_refuses_a_stranger_by_default():
    org, actor = setup_manager()
    recipient = account("default-recipient")
    invitation, token = _addressed(org, actor, recipient.email)

    response = api(account("default-stranger")).post(reverse(REDEEM), {"token": token}, format="json")

    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert OrganizationInvitation.objects.get(pk=invitation.pk).redeemed_at is None
    matched = api(recipient).post(reverse(REDEEM), {"token": token}, format="json")
    assert matched.status_code == 200
    assert OrganizationMembership.objects.filter(organization=org, user=recipient).exists()


def test_addressed_invitation_refuses_its_unverified_recipient():
    org, actor = setup_manager()
    recipient = account("unverified-recipient")
    type(recipient).objects.filter(pk=recipient.pk).update(email_verified_at=None)
    recipient.refresh_from_db()
    invitation, token = _addressed(org, actor, recipient.email)

    response = api(recipient).post(reverse(REDEEM), {"token": token}, format="json")

    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert OrganizationInvitation.objects.get(pk=invitation.pk).redeemed_at is None


def test_unaddressed_invitation_still_redeems_for_anyone():
    org, actor = setup_manager()
    _, token = services_invitations.create_invitation(
        org, actor=actor, governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE], granted_actions=[],
    )
    holder = account("open-link-holder")

    assert api(holder).post(reverse(REDEEM), {"token": token}, format="json").status_code == 200
    assert OrganizationMembership.objects.filter(organization=org, user=holder).exists()


def _declined_and_aged(slug):
    root = superadmin(f"{slug}-root")
    org = Organization.objects.create(name="Declined", slug=slug, review_status="pending_review")
    services_review.decide(org, root, "decline", reason="Not a real organization")
    assert OrganizationReview.objects.filter(organization=org, action="declined").exists()
    aged = timezone.now() - timedelta(days=31)
    OrganizationReview.objects.filter(organization=org).update(created_at=aged)
    Organization.objects.filter(pk=org.pk).update(updated_at=aged)
    return org, root


def test_self_service_reclaims_a_lapsed_declined_slug(settings):
    settings.ORGANIZATION_SELF_CREATION_ENABLED = True
    old, _ = _declined_and_aged("lapsed-self")
    client = APIClient()
    client.force_authenticate(account("lapsed-self-creator"))

    response = client.post(reverse("auth-organizations-self-service"), {"slug": old.slug, "name": "New"}, format="json")

    assert response.status_code == 201, response.data
    assert not Organization.objects.filter(pk=old.pk).exists()
    assert AuditLog.objects.filter(action="organization.deleted", target_id=str(old.pk)).exists()


def test_platform_creation_reclaims_a_lapsed_declined_slug():
    old, root = _declined_and_aged("lapsed-platform")

    response = api(root).post(reverse("admin-organization-list"), {"name": "Replacement", "slug": old.slug},
                              format="json")

    assert response.status_code == 201, response.data
    assert response.data["id"] != old.pk
    assert not Organization.objects.filter(pk=old.pk).exists()
    assert AuditLog.objects.filter(action="organization.deleted", target_id=str(old.pk)).exists()


def _legacy_membership():
    organization = Organization.objects.create(name="Legacy", slug="legacy-grants")
    member = account("legacy-grant-holder")
    membership = OrganizationMembership.objects.create(organization=organization, user=member)
    # A row saved before the grant vocabulary was narrowed still holds a now-forbidden action.
    OrganizationMembership.objects.filter(pk=membership.pk).update(granted_actions=["view_shop"])
    membership.refresh_from_db()
    return organization, member, membership


def test_status_only_admin_edit_keeps_a_legacy_grant_list():
    organization, member, membership = _legacy_membership()
    form = OrganizationMembershipForm(instance=membership, data={
        "organization": organization.pk, "user": member.pk, "status": "suspended",
        "granted_actions": '["view_shop"]', "governance_actions": "[]",
        # A list default renders a hidden initial copy, which the browser posts back.
        "initial-granted_actions": '["view_shop"]', "initial-governance_actions": "[]",
    })

    assert form.is_valid(), form.errors
    form.save()
    membership.refresh_from_db()
    assert (membership.status, membership.granted_actions) == ("suspended", ["view_shop"])


def test_changing_a_legacy_grant_list_to_another_forbidden_value_is_refused():
    organization, member, membership = _legacy_membership()
    form = OrganizationMembershipForm(instance=membership, data={
        "organization": organization.pk, "user": member.pk, "status": "active",
        "granted_actions": '["view_shop", "view_inventory"]', "governance_actions": "[]",
    })

    assert not form.is_valid()
    assert [str(error.message) for error in form.errors.as_data()["granted_actions"]] == [
        "This action cannot be granted through an organization.",
    ]
    membership.refresh_from_db()
    assert membership.granted_actions == ["view_shop"]
