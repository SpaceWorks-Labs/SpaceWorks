"""Machine scope, policy locking and validation regressions from line-operations-03."""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.admin_api import views_machine_job_board, views_machine_session_settings, views_membership_plans
from apps.machines.models import MachineAccessGrant, MachineOperator, MachineUsageEntry, MakerspaceMachineTypePolicy
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MembershipUnit, MemberUnit, StaffUnitScope
from tests.fixed_roles.helpers import assign_builtin_roles, staff_account
from tests.machines.eta_helpers import enable, world
from tests.machines.session_helpers import FEATURES, features
from tests.makerspaces.test_membership_plans import plan
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def outcome(response):
    return response.status_code, response.data.get("code")


def test_oversized_manual_duration_gets_a_field_error():
    lab = world("ops03-minutes", machines=1)
    response = authenticated_client(lab.staff).post(
        reverse("admin-machine-service-printer-typed-manual-usage", args=[lab.space.pk]),
        {"machine_id": lab.machines[0].pk, "duration_minutes": 2**31, "outcome": "success"}, format="json",
    )
    assert (response.status_code, response.data["duration_minutes"][0].code) == (400, "max_value"), response.data
    assert not MachineUsageEntry.objects.filter(machine=lab.machines[0]).exists()


def test_machine_writers_refuse_out_of_scope_member_ids():
    lab = world("ops03-member-scope", machines=1, membership=True)
    enable(lab.space, "member_accounts", "membership")
    lab.space.enabled_features = sorted(set(lab.space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    lab.space.save(update_fields=["enabled_features"])
    actor = staff_account(lab.space, "ops03-unit-machine-manager", "machine_manager", machine_types=(lab.kind,))
    staff_row = MakerspaceMembership.staff_tracks.get(makerspace=lab.space, user=actor)
    inside = MemberUnit.objects.create(makerspace=lab.space, code="IN", name="Inside", slug="inside", path="/IN/")
    outside = MemberUnit.objects.create(makerspace=lab.space, code="OUT", name="Outside", slug="outside", path="/OUT/")
    StaffUnitScope.objects.create(makerspace=lab.space, membership=staff_row, unit=inside)
    member = community_member(lab.space, "ops03-outside")
    MembershipUnit.objects.create(makerspace=lab.space, membership=member, unit=outside)
    machine = lab.machines[0]
    client = authenticated_client(actor)

    for route, args, body in (
        ("admin-machine-usage", [machine.pk], {"member": member.user_id, "hours": "1"}),
        ("admin-machine-service-printer-typed-manual-usage", [lab.space.pk],
         {"member": member.user_id, "machine_id": machine.pk, "duration_minutes": 5, "outcome": "success"}),
        ("admin-machine-operators", [machine.pk], {"user_id": member.user_id, "access_level": "operate"}),
    ):
        response = client.post(reverse(route, args=args), body, format="json")
        assert outcome(response) == (404, "not_found"), (route, response.data)
    assert not MachineUsageEntry.objects.filter(machine=machine).exists()
    assert not MachineOperator.objects.filter(machine=machine, user=member.user).exists()

    row = MachineOperator.objects.create(machine=machine, user=member.user, assigned_by=lab.staff, access_level="operate")
    url = reverse("admin-machine-operator-detail", args=[machine.pk, member.user_id])
    updated = client.patch(url, {"access_level": "manage"}, format="json")
    deleted = client.delete(url)
    assert outcome(updated) == outcome(deleted) == (404, "not_found")
    assert MachineOperator.objects.get(pk=row.pk).access_level == "operate"


def test_operator_authority_is_checked_before_target_resolution():
    lab = world("ops03-operator-oracle", machines=1)
    machine = lab.machines[0]
    actor = community_member(lab.space, "ops03-inventory-operator").user
    assign_builtin_roles(actor, lab.space, "inventory_manager")
    role = community_member(lab.space, "ops03-local")
    MachineOperator.objects.create(machine=machine, user=actor, assigned_by=lab.staff, access_level="operate")
    foreign = world("ops03-operator-foreign", machines=0)
    client = authenticated_client(actor)
    for target_id in (role.user_id, foreign.staff.pk, 999999999):
        response = client.post(
            reverse("admin-machine-operators", args=[machine.pk]),
            {"user_id": target_id, "access_level": "operate"}, format="json",
        )
        assert outcome(response) == (403, "permission_denied"), response.data


def test_machine_booking_bound_handles_impossible_dates():
    lab = world("ops03-machine-bookings", machines=1)
    enable(lab.space, "bookings")
    features(lab.space, {"machines.time_booking"})
    response = authenticated_client(lab.staff).get(
        reverse("admin-machine-bookings", args=[lab.space.pk]), {"from": "2026-02-30T10:00:00"},
    )
    assert (response.status_code, response.data["from"].code) == (400, "invalid"), response.data


def test_retired_machine_image_attach_refuses_before_touching_storage(monkeypatch):
    lab = world("ops03-retired-image", machines=1)
    machine = lab.machines[0]
    image = f"machine/{lab.space.pk}/original.png"
    machine.is_active, machine.image_key = False, image
    machine.save(update_fields=["is_active", "image_key"])

    def unexpected(*args, **kwargs):
        pytest.fail("A retired machine must not finalize a staged image or charge storage.")

    monkeypatch.setattr("apps.admin_api.views_machine_image.public_image_storage.finalize_upload", unexpected)
    monkeypatch.setattr("apps.admin_api.views_machine_image.charge_upload", unexpected)
    response = authenticated_client(lab.staff).put(
        reverse("admin-machine-image", args=[machine.pk]),
        {"object_key": f"machine/{lab.space.pk}/new.png"}, format="json",
    )
    assert outcome(response) == (409, "machine_retired"), response.data
    machine.refresh_from_db()
    assert machine.image_key == image


@pytest.mark.parametrize("operation", ("install", "uninstall"))
def test_module_mutation_maps_django_validation_to_the_typed_refusal(monkeypatch, operation):
    lab = world("ops03-module-error", machines=0)

    def invalid(*args, **kwargs):
        raise DjangoValidationError({"enabled_features": ["A required feature is missing."]})

    monkeypatch.setattr(f"apps.admin_api.views_modules.{operation}_module", invalid)
    response = authenticated_client(lab.staff).post(
        reverse(f"admin-module-{operation}", args=[lab.space.pk]), {"key": "machines"}, format="json",
    )
    assert outcome(response) == (400, f"module_{operation}_refused"), response.data
    assert response.data["detail"] == "A required feature is missing."


def test_access_grant_status_filter_and_scope_are_applied_before_pagination():
    lab = world("ops03-grant-page", machines=2, membership=True)
    keep = lab.machines[0]
    other = world("ops03-grant-other", machines=1, membership=True)
    other_member = community_member(other.space, "ops03-foreign-grantee").user
    MachineAccessGrant.objects.create(makerspace=other.space, machine=other.machines[0],
                                      member=other_member, granted_by=other.staff)
    for i in range(26):
        member = community_member(lab.space, f"ops03-grantee-{i}").user
        MachineAccessGrant.objects.create(makerspace=lab.space, machine=keep, member=member, granted_by=lab.staff)
    expired = community_member(lab.space, "ops03-expired").user
    MachineAccessGrant.objects.create(makerspace=lab.space, machine=keep, member=expired, granted_by=lab.staff,
                                      expires_at=timezone.now() - timedelta(minutes=1))
    url = reverse("admin-machine-access", args=[lab.space.pk])
    client = authenticated_client(lab.staff)
    for page, size in ((1, 24), (2, 2)):
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url, {"status": "live", "page": page})
        assert any(MachineAccessGrant._meta.db_table in query["sql"] and f"LIMIT {size}" in query["sql"]
                   for query in captured), "Grant pagination must bound database rows."
        assert outcome(response) == (200, None), response.data
        assert (response.data["count"], len(response.data["results"])) == (26, size)
        assert all(row["machine"] == keep.pk and row["status"] == "live" for row in response.data["results"])
    invalid = client.get(url, {"status": "unknown"})
    assert (invalid.status_code, invalid.data["status"].code) == (400, "invalid"), invalid.data


@pytest.mark.parametrize(("key", "value"), (("status", "unknown"), ("source", "unknown"), ("until", "bad-date")))
def test_machine_session_filter_errors_use_the_failing_field(key, value):
    lab = world("ops03-session-filter", machines=0)
    features(lab.space, FEATURES)
    response = authenticated_client(lab.staff).get(
        reverse("admin-machine-sessions", args=[lab.space.pk]), {key: value},
    )
    assert (response.status_code, response.data[key].code) == (400, "invalid"), response.data


@pytest.mark.parametrize("screen", ("job", "session"))
def test_policy_writers_read_after_lock_and_keep_other_settings(monkeypatch, screen):
    lab = world(f"ops03-{screen}-policy", machines=0)
    features(lab.space, FEATURES)
    module, lock_fn, policy_module, payload = (
        (views_machine_job_board, "require_module_locked", views_machine_job_board.job_policy, {"max_open_jobs": 2})
        if screen == "job" else
        (views_machine_session_settings, "lock_makerspace", views_machine_session_settings, {"session_max_minutes": 120})
    )
    actual_lock = getattr(module, lock_fn)
    policy_for = policy_module.policy_for
    locked = False

    def lock(*args, **kwargs):
        nonlocal locked
        space = actual_lock(*args, **kwargs)
        if not locked:
            MakerspaceMachineTypePolicy.objects.create(makerspace=space, machine_type=lab.kind, cert_reminder_days=5)
            locked = True
        return space

    def load_policy(*args, **kwargs):
        assert locked, "Policy was read before acquiring the makerspace lock."
        return policy_for(*args, **kwargs)

    monkeypatch.setattr(module, lock_fn, lock)
    monkeypatch.setattr(policy_module, "policy_for", load_policy)
    response = authenticated_client(lab.staff).put(
        reverse(f"admin-machine-type-{screen}-settings", args=[lab.space.pk, lab.kind.pk]), payload, format="json",
    )
    assert outcome(response) == (200, None), response.data
    row = MakerspaceMachineTypePolicy.objects.get(makerspace=lab.space, machine_type=lab.kind)
    field, expected = next(iter(payload.items()))
    assert (row.cert_reminder_days, getattr(row, field)) == (5, expected)


def test_plan_patch_does_not_restore_a_plan_archived_before_the_lock(monkeypatch):
    lab = world("ops03-plan-lock", machines=0, membership=True)
    enable(lab.space, "membership", "member_accounts")
    row = plan(lab.space, "Original")
    archived_at = timezone.now()
    require_module_locked = views_membership_plans.require_module_locked

    def lock(*args, **kwargs):
        space = require_module_locked(*args, **kwargs)
        type(row).objects.filter(pk=row.pk).update(archived_at=archived_at)
        return space

    monkeypatch.setattr(views_membership_plans, "require_module_locked", lock)
    response = authenticated_client(lab.staff).patch(
        reverse("admin-membership-plan-detail", args=[row.pk]), {"name": "Updated"}, format="json",
    )
    assert outcome(response) == (200, None), response.data
    row.refresh_from_db()
    assert (row.name, row.archived_at) == ("Updated", archived_at)


def test_machine_create_refuses_duplicate_name_and_slug():
    lab = world("ops03-duplicate-type", machines=0)
    client = authenticated_client(lab.staff)
    url = reverse("admin-machine-types", args=[lab.space.pk])
    body = {"name": "Distinct name", "slug": "original",
            "capability_config": {"metering_unit": "minutes", "requires_booking": False}}
    created = client.post(url, body, format="json")
    assert outcome(created) == (201, None), created.data
    name = client.post(url, {**body, "name": "distinct NAME", "slug": "other"}, format="json")
    slug = client.post(url, {**body, "name": "Other name"}, format="json")
    assert (name.status_code, name.data["name"].code) == (400, "invalid"), name.data
    assert (slug.status_code, slug.data["slug"].code) == (400, "invalid"), slug.data
