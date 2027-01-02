"""Every organization writer shares the receipt seam without granting tenant identity."""
from types import SimpleNamespace

import pytest
from django.contrib.admin.sites import AdminSite
from django.db import transaction
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog
from apps.organizations import authority_notices as notices, governance
from apps.organizations.admin_memberships import OrganizationMembershipAdmin
from apps.organizations.models import Organization, OrganizationMembership, OrganizationMakerspace
from apps.organizations.services_governance import update_membership
from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
from tests.accounts.account_factories import make_staff
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    org = Organization.objects.create(name="Governance notices", slug="governance-notices")
    people = [User.objects.create_user(name, email=name + "@example.test", email_verified_at=timezone.now())
              for name in ("governor-a", "governor-b", "affected", "unrelated")]
    rows = [OrganizationMembership.objects.create(organization=org, user=user,
            governance_actions=sorted(governance.GOVERNANCE_ACTIONS) if index < 2 else [])
            for index, user in enumerate(people[:3])]
    return SimpleNamespace(org=org, people=people, rows=rows)


def test_gain_restore_loss_summaries_reauthorize_current_governors_and_honor_optional_choice(world):
    w = world
    actor, second, affected, unrelated = w.people
    target = w.rows[2]
    before = EmailLog.objects.order_by("pk").values_list("pk", flat=True).last() or 0
    update_membership(w.org, target.pk, actor=actor, governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE])
    logs = EmailLog.objects.filter(source_kind=notices.SOURCE, pk__gt=before).order_by("pk")
    assert set(logs.values_list("recipient_id", "event")) == {
        (affected.pk, "authority_granted"), (actor.pk, "authority_summary"), (second.pk, "authority_summary")}
    grant = logs.get(recipient=affected)
    assert notices.prepare(grant) is True
    total = EmailLog.objects.count()
    update_membership(w.org, target.pk, actor=actor, governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE])
    assert EmailLog.objects.count() == total
    update_membership(w.org, target.pk, actor=actor, status="suspended")
    assert notices.prepare(grant) is False
    loss = EmailLog.objects.get(source_kind="accounts.authority_change", recipient=affected)
    assert (loss.event, loss.makerspace_id) == ("authority_changed", None)
    from apps.accounts.authority_notices import prepare
    assert prepare(loss) is True
    summary = EmailLog.objects.filter(source_kind=notices.SOURCE, recipient=second, event="authority_summary").last()
    second.optional_notice_events = {"organization.authority_summary": False}
    second.save(update_fields=["optional_notice_events"])
    assert notices.prepare(summary) is False
    update_membership(w.org, target.pk, actor=actor, status="active")
    assert EmailLog.objects.filter(source_kind=notices.SOURCE, recipient=affected, event="authority_granted").count() == 2
    assert EmailLog.objects.filter(source_kind=notices.SOURCE, recipient=unrelated).count() == 0


def test_direct_control_save_and_delete_emit_once_and_rollback_is_silent(world, monkeypatch):
    w = world
    target = w.rows[2]
    target.governance_actions = [governance.MANAGE_ORGANIZATION_PROFILE]
    target.save(update_fields=["governance_actions", "updated_at"])
    admin = OrganizationMembershipAdmin(OrganizationMembership, AdminSite())
    request = RequestFactory().post("/control/organizations/organizationmembership/")
    request.user = User.objects.create_superuser("org-operator", "operator@example.test", "Long secret 239!",
                                                account_kind="platform", role="superadmin")
    # No proof refuses the same entrypoint before a write or a notice.
    from django.core.exceptions import PermissionDenied
    with pytest.raises(PermissionDenied) as denied:
        admin.save_model(request, target, None, True)
    assert denied.value.__cause__.status_code == 403
    assert denied.value.__cause__.get_codes() == "permission_denied"
    monkeypatch.setattr("apps.organizations.admin_memberships.require_recent_reauth", lambda request: None)
    target.governance_actions = []
    admin.save_model(request, target, None, True)
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=target.user).count() == 1
    before = EmailLog.objects.count()
    with pytest.raises(RuntimeError), transaction.atomic():
        target.governance_actions = [governance.MANAGE_ORGANIZATION_PROFILE]
        admin.save_model(request, target, None, True)
        raise RuntimeError("rollback")
    assert EmailLog.objects.count() == before
    target.refresh_from_db()
    target.governance_actions = [governance.MANAGE_ORGANIZATION_PROFILE]
    admin.save_model(request, target, None, True)
    admin.delete_model(request, target)
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=w.people[2]).count() == 2


def test_http_exact_tenant_permission_and_reauth_refusals_create_no_notice(world):
    w = world
    target = w.rows[2]
    url = reverse("admin-organization-membership-detail", kwargs={"pk": w.org.pk, "membership_id": target.pk})
    before = EmailLog.objects.count()
    client = APIClient()
    client.force_authenticate(w.people[0], token=session_token(w.people[0]))
    response = client.patch(url, {"status": "suspended"}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")
    force_recent_authenticate(client, w.people[3])
    response = client.patch(url, {"status": "suspended"}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    force_recent_authenticate(client, w.people[2])
    response = client.patch(url, {"status": "suspended"}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert EmailLog.objects.count() == before


def test_link_removal_and_global_access_changes_notify_only_affected_tenants(world):
    from apps.integrations.models_contract import NotificationEnvelope
    w = world
    spaces = [make_space("org-summary-" + suffix) for suffix in ("a", "b", "foreign")]
    managers = [make_staff(space, username="summary-manager-" + str(index)) for index, space in enumerate(spaces)]
    target = w.rows[2]
    target.granted_actions = ["view_finance"]
    target.save(update_fields=["granted_actions", "updated_at"])
    links = [OrganizationMakerspace.objects.create(organization=w.org, makerspace=space, relationship="affiliate")
             for space in spaces[:2]]
    w.people[2].access_status = "restricted"
    w.people[2].save(update_fields=["access_status"])
    assert set(NotificationEnvelope.objects.filter(source_kind="accounts.authority_summary", event="access_restricted")
        .values_list("makerspace_id", "recipient_id")) == {(spaces[0].pk, managers[0].pk), (spaces[1].pk, managers[1].pk)}
    links[0].delete()
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", event="authority_changed", recipient=w.people[2]).count() == 1
    assert NotificationEnvelope.objects.filter(source_kind="accounts.authority_summary", makerspace=spaces[2]).count() == 0


def test_invitation_acceptance_departure_and_organization_delete_use_the_model_seam(world):
    from apps.organizations.services_invitations import create_invitation, redeem_invitation
    from apps.organizations.services_governance import self_departure, delete_organization
    w = world
    invitee = User.objects.create_user("org-notice-invitee", email="invitee@example.test", email_verified_at=timezone.now())
    invitation, token = create_invitation(w.org, actor=w.people[0],
        governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE], granted_actions=[])
    row = redeem_invitation(token, actor=invitee)
    assert EmailLog.objects.filter(source_kind=notices.SOURCE, recipient=invitee, event="authority_granted").count() == 1
    self_departure(w.org, user=invitee)
    self_departure(w.org, user=invitee)
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=invitee).count() == 1
    before = EmailLog.objects.filter(source_kind="accounts.authority_change", event="authority_changed").count()
    delete_organization(w.org, actor=w.people[0])
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", event="authority_changed").count() == before + 2
    assert Organization.objects.filter(pk=w.org.pk).count() == 0


def test_direct_model_save_and_notice_failure_are_one_transaction(world, monkeypatch):
    row = world.rows[2]
    original = notices.changed
    def failed(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("receipt persistence failure")
    monkeypatch.setattr(notices, "changed", failed)
    before = EmailLog.objects.count()
    row.governance_actions = [governance.MANAGE_ORGANIZATION_PROFILE]
    with pytest.raises(RuntimeError, match="receipt persistence failure"):
        row.save(update_fields=["governance_actions", "updated_at"])
    row.refresh_from_db()
    assert row.governance_actions == []
    assert EmailLog.objects.count() == before


def test_unsaved_authority_attribute_does_not_emit_a_notice(world):
    row = world.rows[2]
    before = EmailLog.objects.count()
    row.governance_actions = [governance.MANAGE_ORGANIZATION_PROFILE]
    row.save(update_fields=["updated_at"])
    assert EmailLog.objects.count() == before
    row.refresh_from_db()
    assert row.governance_actions == []
