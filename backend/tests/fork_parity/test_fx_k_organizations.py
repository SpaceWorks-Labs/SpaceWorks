"""Organization authority and audit parity."""
from threading import Barrier

import pytest
from django.db import close_old_connections, connection, connections
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.organizations import governance, services_governance, services_invitations
from apps.makerspaces.models import Makerspace
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from apps.organizations.services_console import change_link
from apps.organizations.services_profiles import update_profile
from tests.accounts.ua1_helpers import platform
from tests.organizations.test_governance_invitations import setup_manager
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor

pytestmark = pytest.mark.django_db


def test_p3_1_redeem_rechecks_inviter_management_even_when_promised_grants_remain():
    org, creator = setup_manager()
    invite, raw = services_invitations.create_invitation(
        org, actor=creator, governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE],
        granted_actions=[rbac.Action.MANAGE_EVENTS],
    )
    org.memberships.filter(user=creator).update(governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE])
    person = User.objects.create_user(username="fx-k-org-invitee")
    client = APIClient()
    client.force_authenticate(person)

    response = client.post(reverse("auth-organization-invitation-redeem"), {"token": raw}, format="json")

    assert response.status_code == 409, response.data
    assert response.data["code"] == "invitation_grant_changed"
    invite.refresh_from_db()
    assert invite.redeemed_at is None
    assert not org.memberships.filter(user=person).exists()


@pytest.mark.django_db(transaction=True)
def test_p3_2_reciprocal_redeems_lock_users_with_one_ordered_query():
    first, owner = setup_manager()
    other = Organization.objects.create(name="Second organization", slug="fx-k-second-org")
    other_owner = User.objects.create_user(username="fx-k-second-owner")
    OrganizationMembership.objects.create(organization=other, user=other_owner,
                                          governance_actions=[governance.MANAGE_ORGANIZATION_MEMBERS])
    _, first_token = services_invitations.create_invitation(first, actor=owner, governance_actions=[], granted_actions=[])
    _, other_token = services_invitations.create_invitation(other, actor=other_owner, governance_actions=[], granted_actions=[])
    start = Barrier(2)

    def redeem(token, user_id):
        close_old_connections()
        try:
            person = User.objects.get(pk=user_id)
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            user_locks = []

            def record_lock(execute, sql, params, many, ctx):
                if 'FROM "accounts_user"' in sql and "FOR UPDATE" in sql.upper():
                    user_locks.append(sql)
                return execute(sql, params, many, ctx)

            start.wait(timeout=5)
            with connection.execute_wrapper(record_lock):
                row = services_invitations.redeem_invitation(token, actor=person)
            assert len(user_locks) == 1
            assert 'ORDER BY "accounts_user"."id" ASC' in user_locks[0]
            return row.pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as workers:
        left = workers.submit(redeem, first_token, other_owner.pk)
        right = workers.submit(redeem, other_token, owner.pk)
        assert left.result(timeout=15) != right.result(timeout=15)


def test_p3_3_redeem_audits_before_and_after_grants():
    org, creator = setup_manager()
    person = User.objects.create_user(username="fx-k-org-redeem-audit")
    grant = [rbac.Action.MANAGE_EVENTS]
    governance_actions = [governance.MANAGE_ORGANIZATION_PROFILE]
    invite, raw = services_invitations.create_invitation(
        org, actor=creator, governance_actions=governance_actions, granted_actions=grant,
    )
    row = services_invitations.redeem_invitation(raw, actor=person)
    entry = AuditLog.objects.get(action="organization.invitation_redeemed", target_id=str(invite.pk))
    assert entry.meta == {
        "organization_id": org.pk,
        "membership_id": row.pk,
        "before": {"governance_actions": [], "granted_actions": []},
        "after": {"governance_actions": governance_actions, "granted_actions": grant},
    }
    assert raw not in str(entry.meta)


def test_p3_4_organization_delete_audits_each_cascaded_membership():
    org, governor = setup_manager()
    root = platform("fx-k-org-delete-root")
    membership = org.memberships.get(user=governor)
    deleted_id = org.pk
    makerspace = Makerspace.objects.create(name="FX-K organization", slug="fx-k-org-removal")
    link = OrganizationMakerspace.objects.create(organization=org, makerspace=makerspace, relationship="manager")
    change_link(root, org.pk, makerspace.pk)
    services_governance.delete_organization(org, actor=root)

    assert not Organization.objects.filter(pk=deleted_id).exists()
    assert AuditLog.objects.filter(action="organization.link_deleted", target_id=str(link.pk),
                                   makerspace=makerspace, actor=root).exists()
    entry = AuditLog.objects.get(action="organization.membership_deleted", target_id=str(membership.pk), actor=root)
    assert entry.meta["before"] == {
        "status": "active",
        "governance_actions": [governance.MANAGE_ORGANIZATION_MEMBERS, governance.MANAGE_ORGANIZATION_PROFILE],
        "granted_actions": [rbac.Action.MANAGE_EVENTS],
    }


def test_p3_5_profile_visibility_audit_contains_both_values():
    org, actor = setup_manager()
    before = org.public_profile_enabled
    update_profile(org, actor=actor, public_profile_enabled=not before)
    entry = AuditLog.objects.get(action="organization.profile_updated", actor=actor, target_id=str(org.pk))
    assert entry.meta["before"] == {"public_profile_enabled": before}
    assert entry.meta["after"] == {"public_profile_enabled": not before}
