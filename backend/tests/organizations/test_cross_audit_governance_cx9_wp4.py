"""Governance refusals retain exact authority and never bypass session reauthentication."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.audit.models import AuditLog
from apps.organizations import governance
from apps.organizations.models import Organization, OrganizationMembership
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations, pytest.mark.area_auth]


def setup():
    org = Organization.objects.create(name="WP4 governed", slug="wp4-governed")
    actor = User.objects.create_user(username="wp4-governor", access_status="active")
    member = OrganizationMembership.objects.create(organization=org, user=actor,
        governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    return org, actor, member


@pytest.mark.parametrize("operation", ["membership", "invitation", "delete"])
@pytest.mark.parametrize("proof", ["absent", "expired"])
def test_sensitive_governance_routes_require_live_recent_proof_without_domain_writes(operation, proof):
    org, actor, member = setup()
    client = bearer_client(actor, recent=proof == "expired")
    if proof == "expired":
        ReauthenticationSession.objects.filter(user=actor).update(auth_time=timezone.now() - timedelta(minutes=10, seconds=1))
    route, method, body = {
        "membership": ("admin-organization-membership-detail", "patch", {"governance_actions": []}),
        "invitation": ("admin-organization-invitations", "post", {"governance_actions": []}),
        "delete": ("admin-organization-detail", "delete", {}),
    }[operation]
    args = {"pk": org.pk, **({"membership_id": member.pk} if operation == "membership" else {})}
    before = (list(Organization.objects.values()), list(OrganizationMembership.objects.values()), AuditLog.objects.count())
    with no_domain_writes():
        response = getattr(client, method)(reverse(route, kwargs=args), body, format="json")
    assert response.status_code == 403
    assert response.data["code"] == "recent_reauth_required"
    assert (list(Organization.objects.values()), list(OrganizationMembership.objects.values()), AuditLog.objects.count()) == before


@pytest.mark.parametrize("changes", [{"status": "suspended"}, {"governance_actions": []}])
def test_last_governor_http_conflict_retains_authority_and_emits_no_change_audit(changes):
    org, actor, member = setup()
    client = bearer_client(actor, recent=True)
    before = (list(OrganizationMembership.objects.values()), AuditLog.objects.count())
    with no_domain_writes():
        response = client.patch(reverse("admin-organization-membership-detail",
            kwargs={"pk": org.pk, "membership_id": member.pk}), changes, format="json")
    assert response.status_code == 409
    assert response.data["code"] == "organization_conflict"
    assert (list(OrganizationMembership.objects.values()), AuditLog.objects.count()) == before


@pytest.mark.parametrize("operation", ["membership", "invitation", "delete"])
def test_native_staff_grant_cannot_enter_global_organization_governance(operation):
    from tests.accounts.account_factories import grant_staff_role
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for
    org, actor, member = setup()
    space = live_space("wp4-org-native", MODULE_KEYS)
    grant_staff_role(actor, space)
    client = client_for(actor, space, True)
    route, method, body = {
        "membership": ("admin-organization-membership-detail", "patch", {"governance_actions": []}),
        "invitation": ("admin-organization-invitations", "post", {"governance_actions": []}),
        "delete": ("admin-organization-detail", "delete", {}),
    }[operation]
    args = {"pk": org.pk, **({"membership_id": member.pk} if operation == "membership" else {})}
    before = (list(Organization.objects.values()), list(OrganizationMembership.objects.values()), AuditLog.objects.count())
    with no_domain_writes():
        response = getattr(client, method)(reverse(route, kwargs=args), body, format="json")
    assert response.status_code == 403
    assert response.data["code"] == "permission_denied"
    assert (list(Organization.objects.values()), list(OrganizationMembership.objects.values()), AuditLog.objects.count()) == before


def test_successful_membership_mutation_replay_audits_only_the_first_change():
    org, actor, _ = setup()
    target = User.objects.create_user(username="wp4-org-target", access_status="active")
    member = OrganizationMembership.objects.create(organization=org, user=target)
    client = bearer_client(actor, recent=True)
    url = reverse("admin-organization-membership-detail", kwargs={"pk": org.pk, "membership_id": member.pk})
    for _ in range(2):
        response = client.patch(url, {"status": "suspended"}, format="json")
        assert response.status_code == 200
        assert response.data["status"] == "suspended"
    member.refresh_from_db()
    assert member.status == "suspended"
    assert OrganizationMembership.objects.filter(organization=org).count() == 2
    log = AuditLog.objects.get(action="organization.membership_updated", target_id=str(member.pk))
    assert log.actor_id == actor.pk
    assert log.meta == {
        "fields": ["status"], "status": "suspended", "before": {"status": "active"},
        "after": {"status": "suspended"}, "grant_changes": {},
    }


def test_foreign_membership_id_is_identical_to_missing_with_recent_proof():
    org, actor, _ = setup()
    foreign_org = Organization.objects.create(name="WP4 other", slug="wp4-other")
    foreign = OrganizationMembership.objects.create(organization=foreign_org, user=actor)
    client = bearer_client(actor, recent=True)
    before = (list(OrganizationMembership.objects.values()), AuditLog.objects.count())
    responses = []
    for pk in (foreign.pk, foreign.pk + 10000):
        with no_domain_writes():
            response = client.patch(reverse("admin-organization-membership-detail",
                kwargs={"pk": org.pk, "membership_id": pk}), {"status": "suspended"}, format="json")
        assert response.status_code == 404
        # services_governance.update_membership uses Django get_object_or_404; decision 1236: the handler
        # rewrites its model-specific text, so both targets get the bare NotFound() body.
        assert response.data == {"detail": "Not found.", "code": "not_found"}
        assert response.data["detail"].code == "not_found"
        responses.append(response.data)
    assert responses[0] == responses[1]
    assert (list(OrganizationMembership.objects.values()), AuditLog.objects.count()) == before
