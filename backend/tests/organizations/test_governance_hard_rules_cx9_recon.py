"""CX9 C6 cell 167 (organizations): every governance mutation, enumerated from the view source.

Population (drift-guarded): every unsafe method (post/put/patch/delete) of every APIView in
``apps/organizations/views*.py`` plus the member leave route. Each is classified as GOVERNANCE (must
gate on a fresh server proof: ``require_recent_reauth`` in its body or service) or a decided
non-governance write with its reason. Every governance route not already proved by
test_cross_audit_governance_cx9_wp4 (membership / invitation create / delete) is proved here with no
proof and with a proof one second past the window: exact 403 recent_reauth_required, no domain row
and no audit written. Last-governor refusal, one audit per change, non-delegable native authority
and "grants never confer identity" are cited exact proofs.
"""
import ast
from datetime import timedelta
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.audit.models import AuditLog
from apps.organizations import governance
from apps.organizations.models import Organization, OrganizationMembership
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations, pytest.mark.area_auth]
ORG = Path(__file__).resolve().parents[2] / "apps" / "organizations"
GOV = "tests/organizations/test_cross_audit_governance_cx9_wp4.py"
GOVERNANCE = {  # view.method -> proof
    "OrganizationDetailView.delete": f"{GOV}::test_sensitive_governance_routes_require_live_recent_proof_without_domain_writes",
    "OrganizationInvitationListCreateView.post": f"{GOV}::test_sensitive_governance_routes_require_live_recent_proof_without_domain_writes",
    "OrganizationMembershipDetailView.patch": f"{GOV}::test_sensitive_governance_routes_require_live_recent_proof_without_domain_writes",
    "OrganizationInvitationRevokeView.delete": "tests/organizations/test_cross_audit_invitation_lifecycle_cx9_wp4.py::test_another_browser_session_cannot_borrow_recent_governance_proof",
    "OrganizationLinksView.post": "tests/accounts/test_reauthentication_api_links.py::test_link_api_writes_require_recent_session_proof",
    "OrganizationLinkDeleteView.delete": "tests/accounts/test_reauthentication_api_links.py::test_link_api_writes_require_recent_session_proof",
    "OrganizationReviewView.post": "here",
}
NOT_GOVERNANCE = {
    "OrganizationListView.post": "Creates a new organization for the caller (self-creation rules, cited).",
    "OrganizationDetailView.patch": "Public profile text/logo edit; no ownership, grant, link or deletion effect.",
    "OrganizationInvitationRedeemView.post": "The invitee accepting; authority comes from the invitation token.",
    "OrganizationResubmitView.post": "Owner resubmits for platform review; no authority change.",
    "OrganizationSelfServiceView.post": "Self-service creation request; reviewed by the platform before it exists.",
}
CITED = (
    (f"{GOV}::test_last_governor_http_conflict_retains_authority_and_emits_no_change_audit", ()),
    (f"{GOV}::test_successful_membership_mutation_replay_audits_only_the_first_change", ()),
    (f"{GOV}::test_native_staff_grant_cannot_enter_global_organization_governance", ()),
    ("tests/organizations/test_org_authority.py::test_org_action_reaches_every_linked_space_without_conferring_identity", ()),
    ("tests/organizations/test_self_governance.py::test_sensitive_http_mutations_require_recent_reauth", ()),
    ("tests/organizations/test_self_creation.py::test_only_live_verified_unrestricted_accounts_can_create", ()),
    ("tests/organizations/test_reconciliation_account_boundaries.py::test_native_governor_has_no_delegated_authority_but_keeps_internal_departure_rules", ()),
)


def _unsafe_methods():
    found, gated = set(), set()
    for path in sorted(ORG.glob("views*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.ClassDef):
                for method in node.body:
                    if isinstance(method, ast.FunctionDef) and method.name in {"post", "put", "patch", "delete"}:
                        found.add(f"{node.name}.{method.name}")
                        if "require_recent_reauth" in ast.unparse(method):
                            gated.add(f"{node.name}.{method.name}")
    return found, gated


def test_every_organization_mutation_is_classified_and_governance_is_proof_gated():
    found, gated = _unsafe_methods()
    assert found == set(GOVERNANCE) | set(NOT_GOVERNANCE), "A new organization mutation must be classified"
    assert gated == set(GOVERNANCE), "Every governance mutation must call require_recent_reauth itself"
    leave = (ORG / "member_leave.py").read_text(encoding="utf-8")
    assert "require_recent_reauth" in leave
    for proof in GOVERNANCE.values():
        if proof != "here":
            assert_cited(proof, "recent_reauth_required")
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def _setup():
    org = Organization.objects.create(name="Recon governed", slug="recon-governed")
    actor = User.objects.create_user(username="recon-governor", access_status="active")
    OrganizationMembership.objects.create(organization=org, user=actor,
                                          governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    return org, actor


def _rows():
    from apps.organizations.models import OrganizationInvitation, OrganizationMakerspace as Link
    return (list(Organization.objects.values()), list(OrganizationMembership.objects.values()),
            list(Link.objects.values()), list(OrganizationInvitation.objects.values()), AuditLog.objects.count())


def _age(actor, proof):
    if proof == "expired":
        ReauthenticationSession.objects.filter(user=actor).update(auth_time=timezone.now() - timedelta(minutes=10, seconds=1))
    else:
        ReauthenticationSession.objects.filter(user=actor).delete()


@pytest.mark.parametrize("proof", ["absent", "expired"])
def test_platform_review_refuses_a_missing_or_expired_proof_exactly(proof):
    org, _ = _setup()
    root = User.objects.create_superuser(username="recon-review-root", email="recon-review@example.test",
                                         role=User.Role.SUPERADMIN, access_status="active")
    client = bearer_client(root, recent=True)
    _age(root, proof)
    before = _rows()
    with no_domain_writes():
        response = client.post(reverse("admin-organization-review", args=[org.pk]),
                               {"decision": "approve", "reason": "Reviewed"}, format="json")
    assert (response.status_code, response.data.get("code")) == (403, "recent_reauth_required"), response.data
    assert _rows() == before


@pytest.mark.parametrize("proof", ["absent", "expired"])
def test_member_leave_refuses_a_missing_or_expired_proof_exactly(proof):
    import uuid
    from apps.organizations.member_leave import membership_version
    org, actor = _setup()
    second = User.objects.create_user(username="recon-second-governor", access_status="active")
    OrganizationMembership.objects.create(organization=org, user=second,
                                          governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    client = bearer_client(actor, recent=True)
    _age(actor, proof)
    version = membership_version(OrganizationMembership.objects.get(organization=org, user=actor))
    before = _rows()
    with no_domain_writes():
        response = client.post(reverse("member-organization-leave", kwargs={"pk": org.pk}),
                               {"operation_id": str(uuid.uuid4()), "expected_version": version}, format="json")
    assert (response.status_code, response.data.get("code")) == (403, "recent_reauth_required"), response.data
    assert _rows() == before
