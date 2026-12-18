"""D07-R11 (593(1), 744, 230(d)): a machine maintenance run refuses staff standing without machine or maintenance authority.

`MachineScheduleRunView` answered a flat 404 to everybody who lacked authority over the schedule's machine, including a
Booking Manager of the machine's own space. The machines handlers already answer 403 (after the Machines switch) for staff
standing without `manage_machines`; this route now does the same unless the caller holds `run_maintenance`. A Technician
outside their coverage keeps the 404 (230(d)), as does an actor with no standing in the space.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.maintenance.models import MaintenanceSchedule
from tests.fixed_roles.helpers import staff_account
from tests.maintenance.l16_helpers import world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _run(user, schedule):
    return authenticated_client(user).post(f"/api/v1/admin/maintenance/schedules/{schedule.pk}/run",
                                           {"summary": "Cleaned"}, format="json")


@pytest.fixture
def due():
    w = world("d07r11-sched")
    return w, MaintenanceSchedule.objects.create(machine=w.machine, description="Mirror clean", interval_days=30,
                                                 next_due=timezone.localdate() - timedelta(days=1))


def test_standing_staff_without_machine_or_maintenance_authority_gets_403(due):
    w, schedule = due
    booker = staff_account(w.space, "d07r11-sched-booker", "booking_manager")
    assert _run(booker, schedule).status_code == 403
    schedule.refresh_from_db()
    assert schedule.next_due < timezone.localdate()  # nothing ran


def test_uncovered_technician_and_no_standing_keep_the_404(due):
    w, schedule = due
    assert _run(w.tech, schedule).status_code == 404
    other = world("d07r11-sched-away")
    assert _run(other.manager, schedule).status_code == 404


def test_machines_off_is_the_surface_404_before_the_403(due):
    from tests.module_helpers import disable_module
    w, schedule = due
    booker = staff_account(w.space, "d07r11-sched-off", "booking_manager")
    disable_module(w.space, "machines")
    assert _run(booker, schedule).status_code == 404
