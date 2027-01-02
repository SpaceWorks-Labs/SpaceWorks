from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import StaffInvitation
from apps.hosting_requests import provision, retention, workflow
from apps.hosting_requests.models import HostingRequest
from apps.makerspaces.models import Makerspace, default_enabled_modules
from apps.organizations import governance, invitation_delivery, services_invitations
from apps.organizations.models import Organization, OrganizationMakerspace
from apps.space_controls import onboarding
from tests.accounts.account_factories import make_staff
from tests.hosting_requests.helpers import (
    client_for, invited_row, member, member_governor, owned_space, public_row, space, superadmin,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]
S = HostingRequest.Status


def test_control_approval_installs_email_with_production_defaults(monkeypatch):
    assert "email" not in default_enabled_modules()
    monkeypatch.setattr(Makerspace._meta.get_field("enabled_modules"), "default", default_enabled_modules)
    row, _ = public_row()
    approved, created = provision.approve_and_create(superadmin(), row.pk)

    assert (approved.status, approved.created_makerspace_id) == (S.ACCEPTED, created.pk)
    assert "email" in created.enabled_modules
    invitation = StaffInvitation.objects.get(makerspace=created)
    assert (invitation.email, invitation.role_snapshot) == (row.applicant_email, ["space_manager"])


@pytest.mark.parametrize("approve", [provision.approve_and_create, onboarding.approve])
def test_join_approval_locks_owner_first_and_invites_a_plain_member(
        approve, monkeypatch, settings, django_capture_on_commit_callbacks):
    settings.ORGANIZATION_INVITATION_REQUIRE_VERIFIED_EMAIL = True
    _, org = owned_space("joined")
    governor = member_governor(org)
    joiner = member("joiner")
    joiner.email_verified_at = timezone.now()
    joiner.save(update_fields=["email_verified_at"])
    row, _ = invited_row(organization=org, status=S.SUBMITTED, invited_by=governor, applicant_email=joiner.email)

    lock_order = []
    org_lock = Organization.objects.select_for_update
    request_lock = workflow._locked

    def lock_org(*args, **kwargs):
        lock_order.append("organization")
        return org_lock(*args, **kwargs)

    def lock_request(*args, **kwargs):
        lock_order.append("request")
        return request_lock(*args, **kwargs)

    tokens = []
    monkeypatch.setattr(Organization.objects, "select_for_update", lock_org)
    monkeypatch.setattr(workflow, "_locked", lock_request)
    monkeypatch.setattr(invitation_delivery, "send", lambda invite, email, token, actor: tokens.append(token))
    with django_capture_on_commit_callbacks(execute=True):
        approved, created, *_ = approve(superadmin(), row.pk)

    assert lock_order.index("organization") < lock_order.index("request")
    assert (approved.status, approved.created_makerspace_id) == (S.ACCEPTED, created.pk)
    assert OrganizationMakerspace.objects.get(makerspace=created, relationship="owner").organization_id == org.pk
    assert StaffInvitation.objects.get(makerspace=created).role_snapshot == ["space_manager"]
    token, = tokens
    membership = services_invitations.redeem_invitation(token, actor=joiner)
    assert (membership.organization_id, membership.user_id) == (org.pk, joiner.pk)
    assert (membership.governance_actions, membership.granted_actions) == ([], [])
    assert governance.MANAGE_ORGANIZATION_MEMBERS not in governance.actions_for(joiner, org)
    assert governance.MANAGE_ORGANIZATION_MEMBERS in governance.actions_for(governor, org)


@pytest.mark.parametrize("source", ["expired_public", "invited"])
def test_expired_public_rows_and_invitations_do_not_spend_the_public_cap(source):
    email = "applicant@example.test"
    lab = space("cap-test")
    for _ in range(workflow.MAX_OPEN_PER_PERSON):
        if source == "expired_public":
            public_row(status=S.PENDING_VERIFICATION, applicant_email=email,
                       verification_expires_at=timezone.now() - timedelta(hours=1))
        else:
            invited_row(makerspace=lab, applicant_email=email)
    assert workflow.under_open_cap(email)


def test_cancel_refuses_unauthorized_staff_equally_for_existing_and_missing_invitations():
    lab = space("cancel-test")
    staff = make_staff(lab, username="cancel-inventory", role_slug="inventory_manager")
    row, _ = invited_row(makerspace=lab)
    client = client_for(staff)

    for invitation_id in (row.pk, row.pk + 1):
        response = client.post(reverse("admin-makerspace-hosting-invitation-cancel",
                                       kwargs={"makerspace_id": lab.pk, "pk": invitation_id}))
        assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    row.refresh_from_db()
    assert row.status == S.INVITED


def test_retention_keeps_pending_public_request_until_bounded_recovery_closes():
    now = timezone.now()
    submitted = now - timedelta(days=9)
    row, _ = public_row(status=S.PENDING_VERIFICATION, verification_expires_at=submitted + timedelta(days=2))
    HostingRequest.objects.filter(pk=row.pk).update(created_at=submitted)

    assert retention.sweep(now - timedelta(seconds=1)) == {"deleted": 0, "redacted": 0}
    assert retention.sweep(now) == {"deleted": 1, "redacted": 0}
    assert not HostingRequest.objects.filter(pk=row.pk).exists()
