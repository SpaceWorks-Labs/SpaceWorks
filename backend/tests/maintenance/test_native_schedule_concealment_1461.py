"""Decision 1461: uncovered and missing machine schedules share each transport's refusal."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
from apps.makerspaces.local_time import to_local
from tests.maintenance.l16_helpers import in_house, world
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("native, status, code, detail", [
    (True, 403, "permission_denied", "A staff role in this makerspace is required."),
    (False, 404, "not_found", "Not found."),
], ids=["native", "browser"])
def test_uncovered_machine_schedule_matches_missing_and_coverage_allows_a_run(native, status, code, detail):
    w = world("schedule-1461")
    schedule = MaintenanceSchedule.objects.create(
        machine=w.machine, description="Mirror clean", interval_days=30,
        next_due=timezone.localdate() - timedelta(days=1),
    )
    client = client_for(w.tech, w.space, native)
    before = (schedule.next_due, schedule.updated_at)
    audits = AuditLog.objects.filter(makerspace=w.space, action="maintenance.schedule_completed")

    def run(pk):
        return client.post(reverse("admin-machine-maintenance-run", args=[pk]), {"summary": "Cleaned"}, format="json")

    with no_domain_writes():
        hidden = run(schedule.pk)
        missing = run(999999999)
    assert (hidden.status_code, hidden.json()) == (missing.status_code, missing.json()) == (
        status, {"code": code, "detail": detail},
    )
    assert hidden.content == missing.content
    schedule.refresh_from_db()
    assert (schedule.next_due, schedule.updated_at) == before
    assert not MaintenanceLog.objects.filter(machine=w.machine).exists()
    assert not audits.exists()

    in_house(w, coverage=[{"kind": "machine_type", "machine_type": w.kind}])
    response = run(schedule.pk)
    assert (response.status_code, response.json().get("code")) == (201, None)
    log = MaintenanceLog.objects.get(machine=w.machine)
    assert (log.performed_by_id, log.summary) == (w.tech.pk, "Cleaned")
    assert response.json()["schedule_id"] == schedule.pk
    assert response.json()["id"] == log.pk
    schedule.refresh_from_db()
    assert schedule.next_due == to_local(w.space, log.performed_at).date() + timedelta(days=30)
    assert audits.count() == 1
