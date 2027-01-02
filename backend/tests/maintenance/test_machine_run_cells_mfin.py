"""MACH-FINISH: the machine maintenance run route in its live and closed states, with exact outcomes."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines.models import Machine
from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
from tests.maintenance.l16_helpers import world
from tests.maintenance.route_support_cx11b_g3 import send
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machines]


def _due(w):
    return MaintenanceSchedule.objects.create(machine=w.machine, description="Lubricate rails", interval_days=30,
                                              next_due=timezone.localdate() - timedelta(days=1), created_by=w.manager)


def test_a_live_schedule_run_logs_once_and_moves_the_due_date():
    w = world("mfin-run-live")
    schedule = _due(w)
    response = send(client_for(w.manager, w.space, False), "admin-machine-maintenance-run", [schedule.pk], "post",
                    {"summary": "Rails oiled"})
    assert response_pair(response) == (201, None), response.data
    schedule.refresh_from_db()
    assert schedule.next_due == timezone.localdate() + timedelta(days=30)
    log = MaintenanceLog.objects.get(machine=w.machine)
    assert (log.summary, log.performed_by_id) == ("Rails oiled", w.manager.pk)
    assert AuditLog.objects.filter(makerspace=w.space, action="maintenance.schedule_completed").count() == 1


def test_a_deactivated_schedule_and_a_retired_machine_refuse_the_run_and_write_nothing():
    w = world("mfin-run-closed")
    schedule = _due(w)
    client = client_for(w.manager, w.space, False)
    MaintenanceSchedule.objects.filter(pk=schedule.pk).update(is_active=False)
    inactive = send(client, "admin-machine-maintenance-run", [schedule.pk], "post", {"summary": "Too late"})
    assert response_pair(inactive) == EXPECT_INACTIVE, (inactive.status_code, inactive.data)
    MaintenanceSchedule.objects.filter(pk=schedule.pk).update(is_active=True)
    Machine.objects.filter(pk=w.machine.pk).update(is_active=False)
    retired = send(client, "admin-machine-maintenance-run", [schedule.pk], "post", {"summary": "Too late"})
    assert response_pair(retired) == EXPECT_RETIRED, (retired.status_code, retired.data)
    assert not MaintenanceLog.objects.filter(machine=w.machine).exists()
    schedule.refresh_from_db()
    assert schedule.next_due < timezone.localdate()


EXPECT_INACTIVE = (409, "maintenance_schedule_inactive")
EXPECT_RETIRED = (409, "machine_retired")
