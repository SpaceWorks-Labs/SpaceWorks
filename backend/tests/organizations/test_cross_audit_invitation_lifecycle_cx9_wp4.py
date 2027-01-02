"""Real bearer organization invitations: boundary, revocation and non-escalation proofs."""
import hashlib
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.organizations import governance
from apps.organizations.models import OrganizationInvitation, OrganizationMembership
from tests.organizations.test_cross_audit_governance_cx9_wp4 import setup
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations, pytest.mark.area_auth]
REDEEM = "/api/v1/auth/organization-invitations/redeem/"


def invitation(org, actor, client, **changes):
    response = client.post(reverse("admin-organization-invitations", args=[org.pk]), {
        "governance_actions": [governance.MANAGE_ORGANIZATION_PROFILE],
        "granted_actions": [], **changes}, format="json")
    assert (response.status_code, response.data.get("code")) == (201, None), response.data
    row = OrganizationInvitation.objects.get(pk=response.data["id"])
    token = response.data["token"]
    assert row.token_digest == hashlib.sha256(token.encode()).hexdigest()
    assert row.created_by_id == actor.pk
    assert AuditLog.objects.filter(action="organization.invitation_created", target_id=str(row.pk)).count() == 1
    assert token not in str(list(AuditLog.objects.values("meta")))
    return row, token


def snapshot():
    return (list(OrganizationInvitation.objects.order_by("pk").values()),
            list(OrganizationMembership.objects.order_by("pk").values()), AuditLog.objects.count())


@pytest.mark.parametrize("days", [1, 30])
def test_invitation_expiry_bounds_and_http_redemption_replay(days, monkeypatch):
    org, actor, _ = setup()
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    governor = bearer_client(actor, recent=True)
    row, token = invitation(org, actor, governor, expires_in_days=days)
    assert row.expires_at == now + timedelta(days=days)
    listed = governor.get(reverse("admin-organization-invitations", args=[org.pk]))
    assert (listed.status_code, listed.data["count"]) == (200, 1)
    assert {"token", "token_digest", "invitee_email_digest"}.isdisjoint(listed.data["results"][0])
    person = User.objects.create_user(username="wp4-org-redeemer", access_status="active")
    client = bearer_client(person)
    result = client.post(REDEEM, {"token": token}, format="json")
    assert (result.status_code, result.data.get("code")) == (200, None), result.data
    member = OrganizationMembership.objects.get(organization=org, user=person)
    assert (member.governance_actions, member.granted_actions, member.status) == (
        [governance.MANAGE_ORGANIZATION_PROFILE], [], "active")
    row.refresh_from_db()
    assert (row.redeemed_by_id, row.redeemed_at, row.revoked_at) == (person.pk, now, None)
    assert AuditLog.objects.filter(action="organization.invitation_redeemed", target_id=str(row.pk)).count() == 1
    before = snapshot()
    with no_domain_writes():
        replay = client.post(REDEEM, {"token": token}, format="json")
    assert (replay.status_code, replay.data["code"]) == (409, "invitation_redeemed")
    assert snapshot() == before


@pytest.mark.parametrize("days,code", [(0, "min_value"), (31, "max_value")])
def test_invitation_outside_expiry_bounds_refuses_before_write(days, code):
    org, actor, _ = setup()
    client = bearer_client(actor, recent=True)
    before = snapshot()
    with no_domain_writes():
        result = client.post(reverse("admin-organization-invitations", args=[org.pk]),
                             {"expires_in_days": days}, format="json")
    assert result.status_code == 400
    assert set(result.data) == {"expires_in_days"}
    assert [error.code for error in result.data["expires_in_days"]] == [code]
    assert snapshot() == before


@pytest.mark.parametrize("state,code", [("deadline", "invitation_expired"),
    ("revoked", "invitation_revoked"), ("grant_removed", "invitation_grant_changed"),
    ("suspended_member", "organization_membership_suspended")])
def test_closed_or_unbacked_invitation_never_grants_authority(state, code, monkeypatch):
    org, actor, governor_row = setup()
    governor = bearer_client(actor, recent=True)
    row, token = invitation(org, actor, governor)
    person = User.objects.create_user(username="wp4-org-blocked", access_status="active")
    client = bearer_client(person)
    if state == "deadline":
        # Freeze now exactly at the exclusive end boundary.
        now = timezone.now()
        OrganizationInvitation.objects.filter(pk=row.pk).update(expires_at=now)
        monkeypatch.setattr(timezone, "now", lambda: now)
    elif state == "revoked":
        url = reverse("admin-organization-invitation-revoke", args=[row.pk])
        for _ in range(2):
            result = governor.delete(url)
            assert result.status_code == 204
        assert AuditLog.objects.filter(action="organization.invitation_revoked", target_id=str(row.pk)).count() == 1
    elif state == "grant_removed":
        OrganizationMembership.objects.filter(pk=governor_row.pk).update(
            governance_actions=[governance.MANAGE_ORGANIZATION_MEMBERS])
    else:
        OrganizationMembership.objects.create(organization=org, user=person, status="suspended")
    before = snapshot()
    with no_domain_writes():
        result = client.post(REDEEM, {"token": token}, format="json")
    assert (result.status_code, result.data["code"]) == (409, code)
    assert snapshot() == before
    assert rbac.has_any_org_authority(person) is False


@pytest.mark.parametrize("operation", ["create", "revoke", "membership", "delete"])
def test_another_browser_session_cannot_borrow_recent_governance_proof(operation):
    org, actor, member = setup()
    proved = bearer_client(actor, recent=True)
    invite, _ = invitation(org, actor, proved)
    unproved = bearer_client(actor)
    method, url, body = {
        "create": ("post", reverse("admin-organization-invitations", args=[org.pk]), {}),
        "revoke": ("delete", reverse("admin-organization-invitation-revoke", args=[invite.pk]), {}),
        "membership": ("patch", reverse("admin-organization-membership-detail", args=[org.pk, member.pk]),
                       {"governance_actions": []}),
        "delete": ("delete", reverse("admin-organization-detail", args=[org.pk]), {}),
    }[operation]
    before = snapshot()
    with no_domain_writes():
        result = getattr(unproved, method)(url, body, format="json")
    assert (result.status_code, result.data["code"]) == (403, "recent_reauth_required")
    assert snapshot() == before


def test_invitation_delivery_failures_keep_invitation_and_exact_private_delivery_audit(
        monkeypatch, django_capture_on_commit_callbacks):
    from apps.makerspaces.models import MakerspaceMembership
    from apps.organizations.models import OrganizationMakerspace
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    org, actor, _ = setup()
    space = live_space("wp4-org-delivery", MODULE_KEYS)
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    invitee = User.objects.create_user(username="wp4-org-delivery-recipient",
        email="wp4-private@example.test", email_verified_at=timezone.now(), access_status="active")
    client = bearer_client(actor, recent=True)
    calls = []
    def failed_email(**kwargs):
        calls.append(("email", kwargs["to_email"], kwargs["makerspace"], kwargs["connection"], kwargs["persist_body"]))
        raise ConnectionError("WP4 mail provider unavailable")
    def failed_envelope(**kwargs):
        calls.append(("chat", kwargs["recipient"].pk, kwargs["makerspace"].pk))
        raise ConnectionError("WP4 chat outbox unavailable")
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", failed_email)
    monkeypatch.setattr("apps.integrations.notification_outbox.emit", failed_envelope)
    with django_capture_on_commit_callbacks(execute=True):
        row, token = invitation(org, actor, client, invitee_email=invitee.email)
    row.refresh_from_db()
    assert (row.redeemed_at, row.revoked_at, row.redeemed_by_id) == (None, None, None)
    assert row.invitee_email_digest != invitee.email
    assert len(row.invitee_email_digest) == 64
    assert calls == [("email", invitee.email, None, "platform", False), ("chat", invitee.pk, space.pk)]
    log = AuditLog.objects.get(action="organization.invitation_delivered", target_id=str(row.pk))
    assert log.meta == {"organization_id": org.pk, "emailed": False, "chat_offered": False}
    assert token not in str(log.meta) and invitee.email not in str(log.meta)
    assert OrganizationMembership.objects.filter(organization=org, user=invitee).count() == 0
    assert MakerspaceMembership.all_tracks.filter(user=invitee, makerspace=space).count() == 0
