"""FLOW-STAFF 1.0.0 (decisions 1122/1123): state x role x tenancy cells for the staff-authority routes.

Each function is cited by `tests/flows/matrix_staff.py`; keep names stable.
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import StaffInvitation, User
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
from tests.accounts.account_factories import grant_staff_role, make_staff
from tests.return_helpers import authenticated_client
from tests.admin_api.test_staff_roles_api import (  # noqa: F401  (fixtures + helpers)
    PASSWORD, client_for, keys, member, row_of, space, url,
)

pytestmark = pytest.mark.django_db


def _other_space():
    other = Makerspace.objects.create(name="FS B", slug="fs-b")
    other.enabled_modules = sorted({*(other.enabled_modules or []), "email"})
    other.save(update_fields=["enabled_modules"])
    return other


def _role(space, slug):
    return MakerspaceRole.objects.get(makerspace=space, slug=slug)


def _invite(api, space, email):
    from apps.accounts.models import StaffInvitation as Row

    created = api.post(url(space), {"email": email, "roles": ["inventory_manager"]}, format="json")
    assert created.status_code == 201, created.data
    return Row.objects.get(pk=created.data["invitation_id"])


def _inv_url(name, space, row):
    return reverse(name, kwargs={"makerspace_id": space.pk, "invitation_id": row.pk})


def test_staff_role_rows_by_state(space):
    manager = make_staff(space, username="fsm-st-manager", password=PASSWORD)
    target = make_staff(space, username="fsm-st-tech", password=PASSWORD, role_slug="inventory_manager")
    api, row = client_for(manager), row_of(target, space)
    assert api.patch(url(space, row), {"roles": ["handover"]}, format="json").status_code == 200  # active: allowed
    assert api.post(url(space, row, "restore"), format="json").status_code == 400  # active: restore refused
    assert api.post(url(space, row, "revoke"), {}, format="json").status_code == 200  # active: allowed
    assert api.post(url(space, row, "revoke"), {}, format="json").status_code == 400  # revoked: refused
    assert api.patch(url(space, row), {"roles": ["inventory_manager"]}, format="json").status_code == 400
    assert api.post(url(space, row, "restore"), format="json").status_code == 200  # revoked: allowed


def test_staff_role_routes_refuse_other_role_families(space):
    manager = make_staff(space, username="fsm-rf-manager", password=PASSWORD)
    target = make_staff(space, username="fsm-rf-tech", password=PASSWORD, role_slug="inventory_manager")
    row = row_of(target, space)
    person = member(space, "fsm-rf-person")
    calls = [
        ("post", url(space), {"user_id": person.pk, "roles": ["handover"]}),
        ("patch", url(space, row), {"roles": ["handover"]}),
        ("post", url(space, row, "revoke"), {}),
        ("post", url(space, row, "restore"), {}),
        ("post", url(space) + "bulk-invite/", {"invites": [{"email": "fsm-rf@example.com", "roles": ["handover"]}]}),
    ]
    for slug in ("inventory_manager", "handover", "machine_manager", "event_manager"):
        actor = make_staff(space, username=f"fsm-rf-{slug}", password=PASSWORD, role_slug=slug)
        api = client_for(actor)
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (slug, method, path)
    community = client_for(member(space, "fsm-rf-community"))
    for method, path, body in calls:
        assert getattr(community, method)(path, body, format="json").status_code == 403, (method, path)  # RECOVER-MEMBER 1217: exact
    assert row_of(target, space).status == "active" and manager.is_active


def test_staff_role_routes_hide_foreign_ids(space):
    make_staff(space, username="fsm-tn-manager", password=PASSWORD)
    target = make_staff(space, username="fsm-tn-tech", password=PASSWORD, role_slug="inventory_manager")
    row = row_of(target, space)
    other = _other_space()
    foreign = make_staff(other, username="fsm-tn-foreign", password=PASSWORD)
    person = member(space, "fsm-tn-person")
    api = client_for(foreign)
    calls = [
        ("post", url(space), {"user_id": person.pk, "roles": ["handover"]}),
        ("patch", url(space, row), {"roles": ["handover"]}),
        ("post", url(space, row, "revoke"), {}),
        ("post", url(space, row, "restore"), {}),
        ("post", url(space) + "bulk-invite/", {"invites": [{"email": "fsm-tn@example.com", "roles": ["handover"]}]}),
    ]
    for method, path, body in calls:
        assert getattr(api, method)(path, body, format="json").status_code == 404, (method, path)
    # A row of this space addressed through the foreign space's own URL is the same 404.
    assert api.patch(url(other, row), {"roles": ["handover"]}, format="json").status_code == 404
    assert row_of(target, space).status == "active"


def test_invitation_routes_by_state(space):
    manager = make_staff(space, username="fsm-iv-manager", password=PASSWORD)
    api = client_for(manager)
    open_row = _invite(api, space, "fsm-iv-open@example.com")
    assert api.post(_inv_url("admin-staff-invitation-resend", space, open_row), format="json").status_code == 200
    open_row.refresh_from_db()
    assert open_row.revoked_at is not None  # the old link is retired
    expired = _invite(api, space, "fsm-iv-expired@example.com")
    StaffInvitation.objects.filter(pk=expired.pk).update(expires_at=timezone.now() - timedelta(days=1))
    assert api.post(_inv_url("admin-staff-invitation-resend", space, expired), format="json").status_code == 200
    fresh = _invite(api, space, "fsm-iv-revoke@example.com")
    assert api.post(_inv_url("admin-staff-invitation-revoke", space, fresh), format="json").status_code == 200
    for name in ("admin-staff-invitation-revoke", "admin-staff-invitation-resend"):
        assert api.post(_inv_url(name, space, fresh), format="json").status_code == 400  # revoked: refused
        assert api.post(_inv_url(name, space, open_row), format="json").status_code == 400  # superseded: refused
    accepted = _invite(api, space, "fsm-iv-accepted@example.com")
    StaffInvitation.objects.filter(pk=accepted.pk).update(accepted_at=timezone.now())
    for name in ("admin-staff-invitation-revoke", "admin-staff-invitation-resend"):
        assert api.post(_inv_url(name, space, accepted), format="json").status_code == 400  # accepted: refused


def test_invitation_routes_role_families_and_tenancy(space):
    manager = make_staff(space, username="fsm-ir-manager", password=PASSWORD)
    row = _invite(client_for(manager), space, "fsm-ir@example.com")
    other = _other_space()
    foreign = client_for(make_staff(other, username="fsm-ir-foreign", password=PASSWORD))
    inventory = client_for(make_staff(space, username="fsm-ir-inv", password=PASSWORD, role_slug="inventory_manager"))
    for name in ("admin-staff-invitation-revoke", "admin-staff-invitation-resend"):
        assert inventory.post(_inv_url(name, space, row), format="json").status_code == 403
        assert foreign.post(_inv_url(name, space, row), format="json").status_code == 404
        assert foreign.post(_inv_url(name, other, row), format="json").status_code == 404
    row.refresh_from_db()
    assert row.revoked_at is None


def test_accept_invitation_by_state_and_wrong_space(space):
    from apps.accounts.services_staff_invitations import issue

    manager = make_staff(space, username="fsm-ac-manager", password=PASSWORD)
    invitee = User.objects.create_user(username="fsm-ac-invitee", password=PASSWORD, email="fsm-ac@example.com")
    api = client_for(invitee)
    accept = reverse("auth-staff-invitation-accept")

    def attempt(raw, slug=None):
        return api.post(accept, {"token": raw, "makerspace_slug": slug or space.slug}, format="json")

    row, raw = issue(manager, space.pk, email="fsm-ac@example.com", roles=["inventory_manager"])
    assert attempt(raw).status_code == 200  # open: the challenge step
    assert attempt(raw, "fsm-no-such-space").status_code == 400  # wrong space: the same generic refusal
    StaffInvitation.objects.filter(pk=row.pk).update(expires_at=timezone.now() - timedelta(days=1))
    assert attempt(raw).status_code == 400  # expired
    row2, raw2 = issue(manager, space.pk, email="fsm-ac@example.com", roles=["inventory_manager"])
    StaffInvitation.objects.filter(pk=row2.pk).update(revoked_at=timezone.now())
    assert attempt(raw2).status_code == 400  # revoked
    row3, raw3 = issue(manager, space.pk, email="fsm-ac@example.com", roles=["inventory_manager"])
    StaffInvitation.objects.filter(pk=row3.pk).update(accepted_at=timezone.now())
    assert attempt(raw3).status_code == 400  # accepted
    assert not MakerspaceMembership.staff_tracks.filter(makerspace=space, user=invitee).exists()


def test_role_set_and_scope_routes_by_staff_row_state(space):
    from apps.machines.models import MachineType

    manager = make_staff(space, username="fsm-rs-manager", password=PASSWORD)
    target = make_staff(space, username="fsm-rs-tech", password=PASSWORD, role_slug="machine_manager")
    row = row_of(target, space)
    api = client_for(manager)
    machine_type = MachineType.objects.create(makerspace=space, slug="fsm-rs-type", name="FSM type")
    kwargs = {"makerspace_id": space.pk, "membership_id": row.pk}
    assign, scope = reverse("admin-membership-role-assign", kwargs=kwargs), reverse("admin-membership-machine-scope", kwargs=kwargs)
    legacy_assign = reverse("admin-membership-role-m2", kwargs={"pk": row.pk})
    assert api.put(scope, {"machine_type_ids": [machine_type.pk]}, format="json").status_code == 200  # active
    assert api.patch(assign, {"role_id": _role(space, "handover").pk}, format="json").status_code == 200
    assert api.patch(legacy_assign, {"role_id": _role(space, "inventory_manager").pk}, format="json").status_code == 200
    from apps.accounts.staff_account_lifecycle import revoke
    revoke(manager, space.pk, row.pk, reason="fsm")
    assert api.put(scope, {"machine_type_ids": []}, format="json").status_code in (400, 409)  # revoked: refused
    assert api.patch(assign, {"role_id": _role(space, "handover").pk}, format="json").status_code in (400, 409)
    assert api.patch(legacy_assign, {"role_id": _role(space, "handover").pk}, format="json").status_code in (400, 409)
    assert row_of(target, space).status == "revoked"


def test_role_set_and_scope_routes_role_families_and_tenancy(space):
    make_staff(space, username="fsm-rt-manager", password=PASSWORD)
    target = make_staff(space, username="fsm-rt-tech", password=PASSWORD, role_slug="machine_manager")
    row = row_of(target, space)
    other = _other_space()
    foreign = client_for(make_staff(other, username="fsm-rt-foreign", password=PASSWORD))
    inventory = client_for(make_staff(space, username="fsm-rt-inv", password=PASSWORD, role_slug="inventory_manager"))
    handover_id = _role(space, "handover").pk
    kwargs = {"makerspace_id": space.pk, "membership_id": row.pk}
    cells = [
        ("patch", reverse("admin-membership-role-assign", kwargs=kwargs), {"role_id": handover_id}),
        ("put", reverse("admin-membership-machine-scope", kwargs=kwargs), {"machine_type_ids": []}),
        ("patch", reverse("admin-membership-role-m2", kwargs={"pk": row.pk}), {"role_id": handover_id}),
    ]
    for method, path, body in cells:
        assert getattr(inventory, method)(path, body, format="json").status_code in (403, 404), path
        assert getattr(foreign, method)(path, body, format="json").status_code == 404, path
    assert row_of(target, space).assigned_role.slug == "machine_manager"


def test_legacy_membership_delete_by_state(space):
    manager = make_staff(space, username="fsm-ld-manager", password=PASSWORD)
    target = make_staff(space, username="fsm-ld-tech", password=PASSWORD, role_slug="machine_manager")
    row = row_of(target, space)
    api = authenticated_client(manager)
    path = reverse("admin-membership-revoke", kwargs={"pk": row.pk})
    assert api.delete(path).status_code == 204  # active: allowed
    assert api.delete(path).status_code == 400  # revoked: refused, typed
    assert row_of(target, space).status == "revoked"


def test_access_routes_by_account_state_and_role_families(space):
    root = User.objects.create_superuser("fsm-ac-root", password=PASSWORD)
    person = member(space, "fsm-ac-person")
    api = client_for(root)
    restrict = reverse("user-restrict", args=[person.pk])
    restore = reverse("user-restore-access", args=[person.pk])
    assert api.post(restrict, {"status": "restricted", "reason": "fsm"}, format="json").status_code == 200  # active
    assert api.post(restrict, {"status": "suspended", "reason": "fsm"}, format="json").status_code == 200  # restricted
    assert api.post(restore, {}, format="json").status_code == 200  # restricted: allowed
    assert api.post(restore, {}, format="json").status_code == 200  # active: idempotent
    manager = client_for(make_staff(space, username="fsm-ac-manager", password=PASSWORD))
    for path in (restrict, restore):
        assert manager.post(path, {"status": "restricted", "reason": "fsm"}, format="json").status_code in (403, 404)
    person.refresh_from_db()
    assert person.access_status == User.AccessStatus.ACTIVE


def test_reset_password_by_account_state_and_tenancy(space, monkeypatch):
    from django.urls import reverse as rev

    manager = make_staff(space, username="fsm-rp-manager", password=PASSWORD)
    person = member(space, "fsm-rp-person")
    other = _other_space()
    foreign_person = member(other, "fsm-rp-foreign-person")
    api = client_for(manager)
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    sent = api.post(rev("admin-user-reset-password", args=[person.pk]), {}, format="json")
    assert (sent.status_code, sent.data["outcome"]) == (200, "email_sent"), sent.data
    person.access_status = User.AccessStatus.RESTRICTED
    person.save(update_fields=["access_status"])
    # Decision 361: a restricted person signs in to pay, so the reset mail still works for them.
    sent = api.post(rev("admin-user-reset-password", args=[person.pk]), {}, format="json")
    assert (sent.status_code, sent.data["outcome"]) == (200, "email_sent"), sent.data
    person.is_active = False
    person.save(update_fields=["is_active"])
    refused = api.post(rev("admin-user-reset-password", args=[person.pk]), {}, format="json")
    assert (refused.status_code, refused.data["code"]) == (409, "password_reset_unavailable")
    assert api.post(rev("admin-user-reset-password", args=[foreign_person.pk]), {}, format="json").status_code == 404


RETIRED_WRITERS = ("admin-users-space-managers", "admin-users-inventory-managers", "admin-users-machine-managers",
                   "admin-users-event-managers", "admin-users-booking-managers", "admin-users-handover")


def test_retired_staff_writers_refuse_in_every_case(space):
    # The legacy users/<role> writers are retired: they never create anything, whatever the row states.
    other = _other_space()
    manager = client_for(make_staff(space, username="fsm-rw-manager", password=PASSWORD))
    inventory = client_for(make_staff(space, username="fsm-rw-inv", password=PASSWORD, role_slug="inventory_manager"))
    foreign = client_for(make_staff(other, username="fsm-rw-foreign", password=PASSWORD))
    for name in RETIRED_WRITERS:
        body = {"username": f"fsm-rw-{name}", "makerspace_id": space.pk, "role": name.removeprefix("admin-users-").replace("-", "_").removesuffix("s")}
        assert manager.post(reverse(name), body, format="json").status_code == 400, name
        assert inventory.post(reverse(name), body, format="json").status_code == 403, name
        assert foreign.post(reverse(name), body, format="json").status_code in (403, 404), name
    assert not User.objects.filter(username__startswith="fsm-rw-admin-users").exists()
