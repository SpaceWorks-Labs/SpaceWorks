"""The shared machine scope service covers API and control callers exactly once."""
import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import staff_account_services
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.machines.member_scope_services import set_member_machine_scope
from apps.machines.models import Machine, MachineType
from apps.machines.services import assign_operator, remove_operator
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff, make_membership
from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def scope_world(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    space = make_space("machine-authority-notice")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"machines", "staff_admin", "email"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space, username="scope-notice-boss")
    user = make_staff(space, username="scope-notice-target", role_slug="machine_manager",
                      email="machine@example.test", email_verified_at=timezone.now())
    membership = MakerspaceMembership.staff_tracks.get(user=user, makerspace=space)
    kind = MachineType.objects.create(makerspace=space, slug="scope-notice-kind", name="Laser")
    return space, manager, user, membership, kind


def test_scope_gains_losses_noop_rollback_and_wrapped_writer_do_not_duplicate(scope_world):
    space, manager, user, membership, kind = scope_world
    set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[kind.pk])
    assert NotificationEnvelope.objects.filter(source_kind="accounts.staff_role", recipient=user, event="staff_role_changed").count() == 1
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=user).count() == 0
    staff_account_services.change(manager, space.pk, membership.pk, machine_type_ids=[])
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=user, event="staff_role_changed").count() == 1
    before = AuditLog.objects.filter(action="account.authority_notice_queued").count()
    set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[])
    assert AuditLog.objects.filter(action="account.authority_notice_queued").count() == before
    with pytest.raises(RuntimeError), transaction.atomic():
        set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[kind.pk])
        raise RuntimeError("rollback")
    assert list(membership.machine_type_scopes.values_list("machine_type_id", flat=True)) == []
    assert NotificationEnvelope.objects.filter(source_kind="accounts.staff_role", recipient=user).count() == 1


def test_machine_scope_http_exact_refusals_are_silent(scope_world):
    space, manager, user, membership, kind = scope_world
    url = reverse("admin-membership-machine-scope", args=[space.pk, membership.pk])
    client = APIClient()
    client.force_authenticate(manager, token=session_token(manager))
    response = client.put(url, {"machine_type_ids": [kind.pk]}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")
    force_recent_authenticate(client, user)
    response = client.put(url, {"machine_type_ids": [kind.pk]}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    foreign = make_space("machine-authority-foreign")
    outsider = make_staff(foreign, username="scope-foreign-boss")
    force_recent_authenticate(client, outsider)
    response = client.put(url, {"machine_type_ids": [kind.pk]}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert EmailLog.objects.filter(source_kind="accounts.authority_change").count() == 0
    assert NotificationEnvelope.objects.filter(source_kind="accounts.staff_role").count() == 0


def test_direct_machine_operator_admin_loss_is_mandatory_and_gain_optional(scope_world):
    space, manager, _, _, kind = scope_world
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Machine")
    user = User.objects.create_user("operator-notice-target", email="operator@example.test", email_verified_at=timezone.now())
    make_membership(user, space)
    assign_operator(machine, manager, user, "full")
    assert NotificationEnvelope.objects.filter(source_kind="machines.operator_authority", recipient=user).count() == 1
    assign_operator(machine, manager, user, "full")
    assert NotificationEnvelope.objects.filter(source_kind="machines.operator_authority", recipient=user).count() == 1
    assign_operator(machine, manager, user, "manage")
    remove_operator(machine, manager, user)
    remove_operator(machine, manager, user)
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=user).count() == 2


@pytest.mark.django_db(transaction=True)
def test_simultaneous_operator_removal_has_one_loss_receipt(scope_world):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import connections
    space, manager, _, _, kind = scope_world
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Concurrent machine")
    user = User.objects.create_user("concurrent-operator-notice", email="concurrent@example.test", email_verified_at=timezone.now())
    make_membership(user, space)
    assign_operator(machine, manager, user, "full")
    start = Barrier(2)
    def remove():
        try:
            start.wait(timeout=10)
            remove_operator(machine, manager, user)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in [pool.submit(remove), pool.submit(remove)]:
            result.result(timeout=15)
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=user).count() == 1
    assert AuditLog.objects.filter(action="machine.operator_removed", target_id=str(machine.pk)).count() == 1


@pytest.mark.parametrize("role", ["inventory_manager", "machine_manager", "event_manager", "booking_manager",
                                  "handover", "technician", "shop_manager", "fundraising"])
def test_machine_scope_all_nonmanager_roles_are_refused_without_notice(scope_world, role):
    space, _, _, membership, kind = scope_world
    actor = make_staff(space, username="scope-role-" + role, role_slug=role)
    client = APIClient()
    force_recent_authenticate(client, actor)
    response = client.put(reverse("admin-membership-machine-scope", args=[space.pk, membership.pk]),
                          {"machine_type_ids": [kind.pk]}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert EmailLog.objects.filter(source_kind="accounts.authority_change").count() == 0


def test_operator_http_reauth_foreign_role_module_and_success_boundaries(scope_world):
    space, manager, target, _, kind = scope_world
    make_membership(target, space)
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Operator API boundaries")
    url = reverse("admin-machine-operators", args=[machine.pk])
    client = APIClient()
    client.force_authenticate(manager, token=session_token(manager))
    payload = {"user_id": target.pk, "access_level": "full"}
    response = client.post(url, payload, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")
    foreign = make_space("operator-notice-foreign")
    outsider = make_staff(foreign, username="operator-notice-foreign-manager")
    force_recent_authenticate(client, outsider)
    response = client.post(url, payload, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    force_recent_authenticate(client, target)
    response = client.post(url, payload, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")  # no assigned machine scope
    force_recent_authenticate(client, manager)
    space.enabled_modules.remove("machines")
    space.save(update_fields=["enabled_modules"])
    response = client.post(url, payload, format="json")
    assert (response.status_code, response.data["code"]) == (404, "module_disabled")
    assert NotificationEnvelope.objects.filter(source_kind="machines.operator_authority").count() == 0
    space.enabled_modules.append("machines")
    space.save(update_fields=["enabled_modules"])
    response = client.post(url, payload, format="json")
    assert response.status_code == 201
    assert response.data["access_level"] == "full"
    assert NotificationEnvelope.objects.filter(source_kind="machines.operator_authority", recipient=target).count() == 1


def test_old_gain_cannot_replay_after_scope_loss_and_restore_and_intent_failure_rolls_back(scope_world, monkeypatch):
    from apps.integrations.notification_sources import source_eligible
    space, manager, user, membership, kind = scope_world
    set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[kind.pk])
    old = NotificationEnvelope.objects.get(source_kind="accounts.staff_role", recipient=user)
    assert source_eligible(old) is True
    set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[])
    set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[kind.pk])
    assert source_eligible(old) is False
    latest = NotificationEnvelope.objects.filter(source_kind="accounts.staff_role", recipient=user).latest("pk")
    assert source_eligible(latest) is True
    set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[])
    def fail(**kwargs):
        raise RuntimeError("intent persistence failure")
    monkeypatch.setattr("apps.integrations.notification_outbox.emit", fail)
    with pytest.raises(RuntimeError, match="intent persistence failure"):
        set_member_machine_scope(makerspace=space, actor=manager, membership=membership, machine_type_ids=[kind.pk])
    assert list(membership.machine_type_scopes.values_list("machine_type_id", flat=True)) == []
