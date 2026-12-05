"""RECOVER-PLATFORM (decision 1217): who may cancel a hosting invitation, and the tenancy of the cancel routes.

Routes: `admin-makerspace-hosting-invitation-cancel` (needs MANAGE_MAKERSPACE in the inviting makerspace) and
`admin-organization-hosting-invitation-cancel` (needs MANAGE_ORGANIZATION_MEMBERS governance, member accounts only).
Every refusal changes nothing and writes no audit row; the home actor's cancel is the non-404 control (decision 1215).
"""
import pytest

from apps.audit.models import AuditLog
from apps.hosting_requests.models import HostingRequest
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.organizations import governance
from tests.fixed_roles.helpers import staff_account
from tests.hosting_requests.helpers import (
    anonymous, client_for, invited_row, member, member_governor, org_member, owned_space, space, space_manager,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]
S = HostingRequest.Status
MISSING = 987654


def ms_cancel(makerspace, pk):
    return f"/api/v1/admin/makerspaces/{makerspace.pk}/hosting-invitations/{pk}/cancel"


def org_cancel(organization, pk):
    return f"/api/v1/admin/organizations/{organization.pk}/hosting-invitations/{pk}/cancel"


def _cancelled():
    return AuditLog.objects.filter(action="hosting_request.invitation_cancelled").count()


@pytest.mark.parametrize("slug", [role.slug for role in ROLE_CATALOG if role.slug != "space_manager"])
def test_makerspace_cancel_refuses_every_other_built_in_role_with_403(slug):
    lab = space(f"cancel-role-{slug}".replace("_", "-"))
    row, _ = invited_row(makerspace=lab)
    actor = staff_account(lab, f"cancel-actor-{slug}", slug)
    response = client_for(actor).post(ms_cancel(lab, row.pk), format="json")
    assert response.status_code == 403, slug
    assert HostingRequest.objects.get(pk=row.pk).status == S.INVITED and _cancelled() == 0


def test_makerspace_cancel_refuses_anonymous_and_hides_from_a_plain_member_and_accepts_the_space_manager():
    lab = space("cancel-roles-home")
    row, _ = invited_row(makerspace=lab)
    assert anonymous().post(ms_cancel(lab, row.pk), format="json").status_code == 401
    # no staff standing in this space: the same 404 as a missing invitation (481, 494)
    assert client_for(member("cancel-plain")).post(ms_cancel(lab, row.pk), format="json").status_code == 404
    assert HostingRequest.objects.get(pk=row.pk).status == S.INVITED and _cancelled() == 0
    done = client_for(space_manager(lab)).post(ms_cancel(lab, row.pk), format="json")
    assert done.status_code == 200 and done.data["status"] == "withdrawn" and _cancelled() == 1


def test_a_foreign_staff_actor_gets_the_same_answer_for_a_real_and_a_missing_makerspace_invitation():
    home, away = space("cancel-ten-home"), space("cancel-ten-away")
    row, _ = invited_row(makerspace=home)
    foreign = client_for(space_manager(away))
    real = foreign.post(ms_cancel(home, row.pk), format="json")
    missing = foreign.post(ms_cancel(home, MISSING), format="json")
    assert (real.status_code, missing.status_code) == (404, 404)
    assert real.json() == missing.json()
    assert HostingRequest.objects.get(pk=row.pk).status == S.INVITED and _cancelled() == 0
    assert client_for(space_manager(home, "cancel-ten-home-mgr")).post(
        ms_cancel(home, row.pk), format="json").status_code == 200


def test_organization_cancel_needs_member_governance_and_refuses_staff_and_anonymous():
    _lab, organization = owned_space("cancel-org-roles", org_name="Guild")
    row, _ = invited_row(organization=organization)
    profile_only = org_member(organization, "cancel-profile", governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE])
    staff = staff_account(_lab, "cancel-org-staff", "space_manager")
    assert anonymous().post(org_cancel(organization, row.pk), format="json").status_code == 401
    assert client_for(profile_only).post(org_cancel(organization, row.pk), format="json").status_code == 403
    assert client_for(staff).post(org_cancel(organization, row.pk), format="json").status_code == 404
    assert HostingRequest.objects.get(pk=row.pk).status == S.INVITED and _cancelled() == 0
    done = client_for(member_governor(organization, "cancel-governor")).post(
        org_cancel(organization, row.pk), format="json")
    assert done.status_code == 200 and done.data["status"] == "withdrawn" and _cancelled() == 1


def test_a_foreign_organization_governor_gets_the_same_answer_for_a_real_and_a_missing_invitation():
    _a, home = owned_space("cancel-org-ten-home", org_name="Home Guild")
    _b, away = owned_space("cancel-org-ten-away", org_name="Away Guild")
    row, _ = invited_row(organization=home)
    foreign = client_for(member_governor(away, "cancel-away-governor"))
    real = foreign.post(org_cancel(home, row.pk), format="json")
    missing = foreign.post(org_cancel(home, MISSING), format="json")
    assert (real.status_code, missing.status_code) == (404, 404)
    assert real.json() == missing.json()
    assert HostingRequest.objects.get(pk=row.pk).status == S.INVITED and _cancelled() == 0
    assert client_for(member_governor(home, "cancel-home-governor")).post(
        org_cancel(home, row.pk), format="json").status_code == 200
