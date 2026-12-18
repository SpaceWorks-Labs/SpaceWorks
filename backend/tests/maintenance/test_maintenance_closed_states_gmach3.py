"""GAP-MACH3 (decisions 1150/1169): closed states of schedules, technicians, subject schedules and service state.

A deactivated schedule, a retired machine, an archived technician and a subject that is already out of service (or
cannot be taken out of service) each answer with the exact typed refusal or the exact idempotent result, and write
nothing extra. The live effects are proven in `test_machine_upkeep_routes_cx11b_g3.py`,
`test_directory_subject_routes_cx11b_g3.py` and `test_l16_service_state.py`.
"""
from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryAsset
from apps.machines.models import Machine
from apps.maintenance.models import MaintenanceSchedule, SubjectMaintenanceSchedule, TechnicianContact
from tests.maintenance.l16_helpers import external, world
from tests.maintenance.route_support_cx11b_g3 import send
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machines]


def _schedule(w, **fields):
    return MaintenanceSchedule.objects.create(machine=w.machine, description="Inspect", interval_days=30,
                                              next_due=timezone.localdate() + timedelta(days=5), created_by=w.manager,
                                              **fields)


def _audits(w, action):
    return AuditLog.objects.filter(makerspace=w.space, action=action).count()


# --- machine schedules ----------------------------------------------------------------------------------------
def test_patching_an_inactive_schedule_is_the_typed_409_and_changes_nothing():
    w = world("gmach3-sched-inactive")
    row = _schedule(w, is_active=False)
    response = send(client_for(w.manager, w.space, False), "admin-maintenance-schedule-detail", [row.pk], "patch",
                    {"description": "Changed"})
    assert response_pair(response) == (409, "maintenance_schedule_inactive")
    assert MaintenanceSchedule.objects.get(pk=row.pk).description == "Inspect"
    assert _audits(w, "maintenance.schedule_updated") == 0


def test_deactivating_twice_is_an_idempotent_200_with_one_audit_row():
    w = world("gmach3-sched-deactivate")
    row = _schedule(w)
    client = client_for(w.manager, w.space, False)
    for _ in range(2):
        response = send(client, "admin-maintenance-schedule-deactivate", [row.pk], "post")
        assert response.status_code == 200 and response.data["is_active"] is False
    assert MaintenanceSchedule.objects.get(pk=row.pk).is_active is False
    assert _audits(w, "maintenance.schedule_deactivated") == 1


def test_a_retired_machine_refuses_schedule_create_patch_and_deactivate_with_the_typed_409():
    w = world("gmach3-sched-retired")
    row = _schedule(w)
    Machine.objects.filter(pk=w.machine.pk).update(is_active=False)
    client = client_for(w.manager, w.space, False)
    created = send(client, "admin-maintenance-schedule-list-create", [w.space.pk, w.machine.pk], "post",
                   {"description": "New", "interval_days": 14, "next_due": "2099-01-01"})
    patched = send(client, "admin-maintenance-schedule-detail", [row.pk], "patch", {"description": "Changed"})
    deactivated = send(client, "admin-maintenance-schedule-deactivate", [row.pk], "post")
    assert [response_pair(r) for r in (created, patched, deactivated)] == [(409, "machine_retired")] * 3
    after = MaintenanceSchedule.objects.get(pk=row.pk)
    assert (after.description, after.is_active) == ("Inspect", True)
    assert MaintenanceSchedule.objects.filter(machine=w.machine).count() == 1


# --- technicians ----------------------------------------------------------------------------------------------
def test_archiving_a_technician_twice_is_idempotent_with_one_audit_row_and_the_row_is_kept():
    w = world("gmach3-tech-archive")
    row = external(w)
    client = client_for(w.manager, w.space, False)
    for _ in range(2):
        response = send(client, "admin-technician-detail", [row.pk], "delete")
        assert response.status_code == 200 and response.data["is_archived"] is True
    assert TechnicianContact.objects.get(pk=row.pk).is_archived is True
    assert _audits(w, "technician.archived") == 1


def test_an_archived_technician_stays_editable_as_a_retained_directory_row():
    # Owner question (report GAP-MACH3): editing an archived entry is allowed today; archiving only hides it from
    # dispatch and from the default lists. The safe contract is kept; nothing is un-archived by the edit.
    w = world("gmach3-tech-edit")
    row = external(w)
    client = client_for(w.manager, w.space, False)
    send(client, "admin-technician-detail", [row.pk], "delete")
    response = send(client, "admin-technician-detail", [row.pk], "patch", {"notes": "Moved away"})
    assert response.status_code == 200
    after = TechnicianContact.objects.get(pk=row.pk)
    assert (after.notes, after.is_archived) == ("Moved away", True)


# --- subject (item / room) schedules --------------------------------------------------------------------------
def test_a_deactivated_subject_schedule_is_reactivated_by_patch_and_audited_with_the_field():
    w = world("gmach3-subject-reactivate")
    row = SubjectMaintenanceSchedule.objects.create(makerspace=w.space, subject_type="bookable_space", room=w.room,
        description="Check tools", interval_days=14, next_due=date(2099, 1, 1), is_active=False)
    response = send(client_for(w.manager, w.space, False), "admin-subject-maintenance-detail", [row.pk], "patch",
                    {"is_active": True})
    assert response.status_code == 200
    assert SubjectMaintenanceSchedule.objects.get(pk=row.pk).is_active is True
    entry = AuditLog.objects.get(makerspace=w.space, action="maintenance.subject_schedule_updated")
    assert entry.meta["fields"] == ["is_active"]


# --- service state --------------------------------------------------------------------------------------------
def _state(w, **body):
    return authenticated_client(w.manager).post(f"/api/v1/admin/makerspaces/{w.space.pk}/service-state", body,
                                                format="json")


def test_a_running_machine_cannot_be_taken_out_of_service_and_a_machine_in_maintenance_is_idempotent():
    w = world("gmach3-state-machine")
    Machine.objects.filter(pk=w.machine.pk).update(status="running")
    refused = _state(w, subject_type="machine", subject_id=w.machine.pk, in_service=False)
    assert (refused.status_code, refused.data["code"]) == (409, "machine_running")
    assert Machine.objects.get(pk=w.machine.pk).status == "running"
    Machine.objects.filter(pk=w.machine.pk).update(status="maintenance")
    again = _state(w, subject_type="machine", subject_id=w.machine.pk, in_service=False)
    assert again.status_code == 200 and again.data["state"] == "maintenance"
    assert Machine.objects.get(pk=w.machine.pk).status == "maintenance"


def test_a_unit_that_is_not_in_the_source_state_cannot_change_service_state_with_the_typed_409():
    w = world("gmach3-state-unit")
    in_maintenance = InventoryAsset.objects.create(makerspace=w.space, product=w.product, asset_tag="GM3-1",
                                                   status=InventoryAsset.Status.MAINTENANCE)
    available = InventoryAsset.objects.create(makerspace=w.space, product=w.product, asset_tag="GM3-2",
                                              status=InventoryAsset.Status.AVAILABLE)
    out = _state(w, subject_type="inventory_asset", subject_id=in_maintenance.pk, in_service=False)
    back = _state(w, subject_type="inventory_asset", subject_id=available.pk, in_service=True)
    assert [(r.status_code, r.data["code"]) for r in (out, back)] == [(409, "asset_state")] * 2
    assert InventoryAsset.objects.get(pk=in_maintenance.pk).status == "maintenance"
    assert InventoryAsset.objects.get(pk=available.pk).status == "available"
