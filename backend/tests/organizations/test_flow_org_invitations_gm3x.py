"""GAP-MEMBER3B (1150, 1169): organization invitations over HTTP, with exact statuses and codes.

Create is governance-gated BEFORE the body is read (a plain member sending an invalid body is a 403, never a 400);
a stranger and an unknown organization answer identically; revoke is idempotent and refuses a redeemed invitation;
redeem is single-use and an unknown token is the exact 404.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.organizations import governance
from apps.organizations.models import OrganizationInvitation, OrganizationMembership
from tests.organizations.test_flow_member_org_routes_gmem3 import _client, _recent_reauth, _world  # noqa: F401

pytestmark = pytest.mark.django_db


def _create(client, org_pk, body):
    return client.post(reverse("admin-organization-invitations", kwargs={"pk": org_pk}), body, format="json")


def _revoke(client, pk):
    return client.delete(reverse("admin-organization-invitation-revoke", kwargs={"pk": pk}))


def _redeem(client, token):
    return client.post(reverse("auth-organization-invitation-redeem"), {"token": token}, format="json")


def test_the_governor_creates_an_invitation_once_and_a_plain_member_is_refused_403_before_the_body_is_read():
    org, governor, plain, _ = _world("gm3x-inv-create")
    created = _create(_client(governor), org.pk, {"governance_actions": [], "granted_actions": []})
    assert created.status_code == 201, created.data
    assert len(created.data["token"]) >= 20 and OrganizationInvitation.objects.filter(organization=org).count() == 1
    assert AuditLog.objects.filter(action="organization.invitation_created", actor=governor).count() == 1
    for body in ({}, {"expires_in_days": 99}, {"governance_actions": ["no-such-action"]}):
        refused = _create(_client(plain), org.pk, body)
        assert (refused.status_code, refused.data["code"]) == (403, "permission_denied"), (body, refused.data)
    assert OrganizationInvitation.objects.filter(organization=org).count() == 1
    assert not AuditLog.objects.filter(actor=plain).exists()


def test_a_governor_cannot_invite_with_more_authority_than_they_hold_and_a_bad_body_is_400():
    org, governor, _plain, _ = _world("gm3x-inv-escalate")
    own = OrganizationMembership.objects.get(organization=org, user=governor)
    OrganizationMembership.objects.filter(pk=own.pk).update(governance_actions=[governance.MANAGE_ORGANIZATION_MEMBERS])
    bad = _create(_client(governor), org.pk, {"expires_in_days": 99})
    assert bad.status_code == 400 and "expires_in_days" in bad.data
    over = _create(_client(governor), org.pk, {"governance_actions": sorted(governance.GOVERNANCE_ACTIONS)})
    assert (over.status_code, over.data["code"]) == (403, "permission_denied")
    assert not OrganizationInvitation.objects.filter(organization=org).exists()


def test_a_stranger_gets_exactly_what_an_unknown_organization_gets_on_create_and_revoke():
    org, governor, _plain, stranger = _world("gm3x-inv-foreign")
    token_row = _create(_client(governor), org.pk, {}).data
    real = _create(_client(stranger), org.pk, {"expires_in_days": 99})
    ghost = _create(_client(stranger), 999999, {"expires_in_days": 99})
    assert real.status_code == ghost.status_code == 404 and real.data == ghost.data
    row = OrganizationInvitation.objects.get(organization=org)
    real_revoke, ghost_revoke = _revoke(_client(stranger), row.pk), _revoke(_client(stranger), 999999)
    assert real_revoke.status_code == ghost_revoke.status_code == 404 and real_revoke.data == ghost_revoke.data
    row.refresh_from_db()
    assert row.revoked_at is None and token_row["token"]


def test_revoking_is_204_once_idempotent_after_a_plain_member_is_refused_403_and_refuses_a_redeemed_invitation_409():
    org, governor, plain, _ = _world("gm3x-inv-revoke")
    row = OrganizationInvitation.objects.get(pk=_create(_client(governor), org.pk, {}).data["id"])
    refused = _revoke(_client(plain), row.pk)
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    row.refresh_from_db()
    assert row.revoked_at is None
    assert _revoke(_client(governor), row.pk).status_code == 204
    row.refresh_from_db()
    stamp = row.revoked_at
    assert stamp is not None
    assert _revoke(_client(governor), row.pk).status_code == 204
    row.refresh_from_db()
    assert row.revoked_at == stamp
    assert AuditLog.objects.filter(action="organization.invitation_revoked").count() == 1
    fresh = _create(_client(governor), org.pk, {}).data
    joiner = User.objects.create_user(username="gm3x-inv-joiner")
    assert _redeem(_client(joiner), fresh["token"]).status_code == 200
    redeemed = _revoke(_client(governor), fresh["id"])
    assert (redeemed.status_code, redeemed.data["code"]) == (409, "invitation_redeemed")


def test_redeeming_is_single_use_a_revoked_one_is_409_and_an_unknown_token_is_the_exact_404():
    org, governor, _plain, _ = _world("gm3x-inv-redeem")
    first = _create(_client(governor), org.pk, {}).data
    joiner = User.objects.create_user(username="gm3x-inv-redeemer")
    ok = _redeem(_client(joiner), first["token"])
    assert ok.status_code == 200, ok.data
    assert OrganizationMembership.objects.filter(organization=org, user=joiner).count() == 1
    again = _redeem(_client(joiner), first["token"])
    assert (again.status_code, again.data["code"]) == (409, "invitation_redeemed")
    second = _create(_client(governor), org.pk, {}).data
    assert _revoke(_client(governor), second["id"]).status_code == 204
    revoked = _redeem(_client(User.objects.create_user(username="gm3x-inv-late")), second["token"])
    assert (revoked.status_code, revoked.data["code"]) == (409, "invitation_revoked")
    unknown = _redeem(_client(joiner), "x" * 43)
    assert unknown.status_code == 404
    assert OrganizationMembership.objects.filter(organization=org).count() == 3
    assert _redeem(APIClient(), first["token"]).status_code == 401
