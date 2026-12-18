"""FLOW-STAFF 1.0.0 (decision 1122): edit-in-every-state, role-family and tenancy conditions for staff editing."""

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces import limits
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
from tests.accounts.account_factories import grant_staff_role, make_staff
from tests.return_helpers import authenticated_client
from tests.admin_api.test_staff_roles_api import (  # noqa: F401  (fixtures + helpers)
    PASSWORD, client_for, keys, member, row_of, space, url,
)

pytestmark = pytest.mark.django_db


def _role(space, slug):
    return MakerspaceRole.objects.get(makerspace=space, slug=slug)


def _revoked_staff(space, username, slug="inventory_manager"):
    person = member(space, username)
    grant_staff_role(person, space, role_slug=slug, status="revoked")
    return person


def test_restoring_community_access_does_not_double_count_a_retained_staff_row(space, monkeypatch):
    # 527: a retained (even revoked) staff row already owns its seat; restoring ACCESS adds none.
    make_staff(space, username="fs-seat-manager", password=PASSWORD)
    person = _revoked_staff(space, "fs-seat-person")
    person.access_status = User.AccessStatus.RESTRICTED
    person.save(update_fields=["access_status"])
    seats = MakerspaceMembership.staff_tracks.filter(makerspace=space).count()
    monkeypatch.setattr(limits, "resource_limit", lambda makerspace, key: seats if key == "staff" else None)
    root = User.objects.create_superuser("fs-seat-root", password=PASSWORD)
    response = client_for(root).post(reverse("user-restore-access", args=[person.pk]), {}, format="json")
    assert response.status_code == 200, response.data
    person.refresh_from_db()
    assert person.access_status == User.AccessStatus.ACTIVE
    assert AuditLog.objects.filter(action="user.access_restored", target_id=person.pk).exists()


def test_legacy_membership_revoke_is_403_for_staff_without_manage_makerspace_and_404_across_tenants(space):
    other = Makerspace.objects.create(name="FS other", slug="fs-other")
    other.enabled_modules = sorted({*(other.enabled_modules or []), "email"})
    other.save(update_fields=["enabled_modules"])
    inventory = make_staff(space, username="fs-inv", password=PASSWORD, role_slug="inventory_manager")
    handover = make_staff(space, username="fs-hand", password=PASSWORD, role_slug="machine_manager")
    foreign = make_staff(other, username="fs-foreign", password=PASSWORD, role_slug="inventory_manager")
    api = authenticated_client(inventory)
    own = reverse("admin-membership-revoke", kwargs={"pk": row_of(handover, space).pk})
    assert api.delete(own).status_code == 403  # 593/1069: staff standing, base action missing
    assert api.delete(reverse("admin-membership-revoke", kwargs={"pk": row_of(foreign, other).pk})).status_code == 404
    assert row_of(handover, space).status == "active"


def test_reset_password_is_403_for_staff_without_manage_makerspace(space):
    inventory = make_staff(space, username="fs-rp-inv", password=PASSWORD, role_slug="inventory_manager")
    person = member(space, "fs-rp-member")
    response = client_for(inventory).post(reverse("admin-user-reset-password", args=[person.pk]), {}, format="json")
    assert response.status_code == 403, response.data
    person.refresh_from_db()
    assert not person.must_change_password


def test_role_assign_route_refuses_a_revoked_staff_row(space):
    manager = make_staff(space, username="fs-ra-manager", password=PASSWORD)
    person = _revoked_staff(space, "fs-ra-person")
    row = row_of(person, space)
    before = (row.assigned_role_id, row.status)
    handover = _role(space, "handover")
    response = client_for(manager).patch(
        reverse("admin-membership-role-assign", kwargs={"makerspace_id": space.pk, "membership_id": row.pk}),
        {"role_id": handover.pk}, format="json")
    assert response.status_code in (400, 409), response.data
    row.refresh_from_db()
    assert (row.assigned_role_id, row.status) == before


def test_machine_scope_route_refuses_a_revoked_staff_row(space):
    from apps.machines.models import MachineType

    manager = make_staff(space, username="fs-ms-manager", password=PASSWORD)
    person = _revoked_staff(space, "fs-ms-person", slug="machine_manager")
    row = row_of(person, space)
    machine_type = MachineType.objects.create(makerspace=space, slug="fs-ms-type", name="FS type")
    response = client_for(manager).put(
        reverse("admin-membership-machine-scope", kwargs={"makerspace_id": space.pk, "membership_id": row.pk}),
        {"machine_type_ids": [machine_type.pk]}, format="json")
    assert response.status_code in (400, 409), response.data
    assert not row.machine_type_scopes.exists()


def test_grant_refuses_a_restricted_community_member(space):
    manager = make_staff(space, username="fs-gr-manager", password=PASSWORD)
    person = member(space, "fs-gr-person")
    person.access_status = User.AccessStatus.RESTRICTED
    person.save(update_fields=["access_status"])
    response = client_for(manager).post(url(space), {"user_id": person.pk, "roles": ["inventory_manager"]},
                                        format="json")
    assert response.status_code in (400, 409), response.data
    assert not MakerspaceMembership.staff_tracks.filter(makerspace=space, user=person).exists()


def test_resend_audits_the_link_it_retires(space):
    from apps.accounts.models import StaffInvitation

    manager = make_staff(space, username="fs-rs-manager", password=PASSWORD)
    api = client_for(manager)
    created = api.post(url(space), {"email": "fs-rs@example.com", "roles": ["inventory_manager"]}, format="json")
    assert created.status_code == 201, created.data
    old = StaffInvitation.objects.get(pk=created.data["invitation_id"])
    resent = api.post(reverse("admin-staff-invitation-resend", kwargs={"makerspace_id": space.pk, "invitation_id": old.pk}),
                      format="json")
    assert resent.status_code == 200, resent.data
    old.refresh_from_db()
    assert old.revoked_at is not None
    assert AuditLog.objects.filter(action="staff_invitation.revoked", makerspace=space).exists()
