"""Every live organization console method: authentication and foreign-ID concealment."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.organizations import urls_admin
from apps.organizations.models import Organization, OrganizationInvitation, OrganizationMembership
from tests.modules.switch_matrix_helpers import _methods
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.organizations.test_authority_census_cx9_wp4r3b import retained, world
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations]
# Foreign governors pass surface_policy; views must still conceal unrelated organizations.
# A person with no elevated authority is independently refused by surface_policy first.
POLICY = {
    ("admin-organization-review-queue", "GET"): (403, "permission_denied"),
    ("admin-organization-review", "GET"): (404, "not_found"),
    ("admin-organization-review", "POST"): (403, "permission_denied"),
    ("admin-organization-resubmit", "POST"): (404, "not_found"),
    ("admin-organization-member-rollup", "GET"): (404, "not_found"),
    ("admin-organization-hours-bank", "GET"): (404, "not_found"),
    ("admin-organization-hours-ledger", "GET"): (404, "not_found"),
    ("admin-organization-membership-detail", "PATCH"): (404, "not_found"),
    ("admin-organization-links", "GET"): (403, "permission_denied"),
    ("admin-organization-links", "POST"): (403, "permission_denied"),
    ("admin-organization-link-delete", "DELETE"): (403, "permission_denied"),
    ("admin-organization-list", "GET"): (200, None),
    ("admin-organization-list", "POST"): (403, "permission_denied"),
    ("admin-organization-detail", "GET"): (404, "not_found"),
    ("admin-organization-detail", "PATCH"): (404, "not_found"),
    ("admin-organization-detail", "DELETE"): (404, "not_found"),
    ("admin-organization-email-sender", "GET"): (404, "not_found"),
    ("admin-organization-email-sender", "PUT"): (404, "not_found"),
    ("admin-organization-memberships", "GET"): (404, "not_found"),
    ("admin-organization-invitations", "GET"): (404, "not_found"),
    ("admin-organization-invitations", "POST"): (404, "not_found"),
    ("admin-organization-invitation-revoke", "DELETE"): (404, "not_found"),
}


def operations():
    return [(entry, method) for entry in urls_admin.urlpatterns
            for method in sorted(_methods(entry.callback))]


def test_every_live_method_has_an_independent_expected_policy():
    assert {(entry.name, method) for entry, method in operations()} == set(POLICY)


def send(client, entry, method, org, space, member, invitation, *, missing=False):
    values = {"pk": invitation.pk if entry.name == "admin-organization-invitation-revoke" else org.pk,
              "membership_id": member.pk, "makerspace_id": space.pk}
    kwargs = {name: 2147483647 if missing else values[name] for name in entry.pattern.converters}
    return getattr(client, method.lower())(reverse(entry.name, kwargs=kwargs), {}, format="json")


@pytest.mark.parametrize("identity", ["anonymous", "restricted", "suspended", "outsider", "foreign_governor"])
def test_all_console_methods_refuse_ineligible_identity_before_writes(identity):
    org, spaces, _, governor, member = world()
    invitation = OrganizationInvitation.objects.create(organization=org, created_by=governor,
        token_digest="b" * 64, expires_at=timezone.now() + timedelta(days=1))
    actor = governor if identity not in {"outsider", "foreign_governor"} else User.objects.create_user(
        username="census-stranger", access_status="active")
    if identity == "foreign_governor":
        own = Organization.objects.create(name="Other governed organization", slug="other-governed")
        OrganizationMembership.objects.create(organization=own, user=actor,
            governance_actions=["manage_organization_profile"])
    client = APIClient() if identity == "anonymous" else bearer_client(actor, recent=True)
    if identity in {"restricted", "suspended"}:
        User.objects.filter(pk=actor.pk).update(access_status=identity)
    expected = {"anonymous": (401, "not_authenticated"),
                "restricted": (401, "account_restricted"),
                "suspended": (401, "account_suspended"),
                "outsider": (403, "permission_denied")}.get(identity)
    before = retained(), list(OrganizationInvitation.objects.order_by("pk").values())
    visited = set()
    for entry, method in operations():
        case = (entry.name, method)
        assert case in POLICY, "New organization method requires an explicit policy"
        with no_domain_writes():
            response = send(client, entry, method, org, spaces[0], member, invitation)
        want = expected or POLICY[case]
        if identity in {"outsider", "foreign_governor"} and "makerspace_id" in entry.pattern.converters:
            # A tenant named in the path is concealed from a person with no standing there (481/494):
            # the same 404 a missing makerspace gives, whatever the route's own policy would say.
            want = (404, "not_found")
        assert (response.status_code, response.data.get("code")) == want, case
        if identity in {"outsider", "foreign_governor"}:
            if want == (200, None):
                assert response.data == {"count": 1, "next": None, "previous": None, "results": [{
                    "id": own.pk, "slug": own.slug, "name": own.name, "is_active": True,
                    "review_status": "approved", "governance_actions": ["manage_organization_profile"],
                    "granted_actions": [],
                }]}
            else:
                with no_domain_writes():
                    absent = send(client, entry, method, org, spaces[0], member, invitation, missing=True)
                assert (absent.status_code, absent.data) == (response.status_code, response.data), case
        assert (retained(), list(OrganizationInvitation.objects.order_by("pk").values())) == before
        visited.add(case)
    assert visited == set(POLICY)
