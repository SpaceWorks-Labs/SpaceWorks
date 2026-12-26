"""Workshop and desk commands sent twice: usage, repairs, returns, kiosk and closing a failed job."""
from datetime import date

import pytest
from django.urls import reverse

from apps.audit.command_retry import REPEAT_HEADER
from apps.audit.models import AuditLog
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests.models import ReturnEvent
from apps.machines.models import MachineUsageEntry
from apps.maintenance.models import (
    MaintenanceLog, MaintenanceSchedule, SubjectMaintenanceLog, SubjectMaintenanceSchedule,
)
from tests.maintenance.l16_helpers import world
from tests.return_helpers import (
    authenticated_client, make_issued_request, make_member, make_product, make_return_evidence, make_space,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.admin_api.views_machine_service_actions.MachineServiceCloseFailedView:POST",
    "apps.admin_api.views_machine_service_printer.MachineServiceTypedManualUsageView:POST",
    "apps.hardware_requests.handover_views.ReturnRequestView:POST",
    "apps.hardware_requests.kiosk_views.KioskOnlineCommandView:POST",
    "apps.maintenance.repairs.views_maintenance.MachineScheduleRunView:POST",
    "apps.maintenance.repairs.views_maintenance.SubjectScheduleRunView:POST",
    "apps.maintenance.views_logs.MaintenanceLogListCreateView:POST",
)


def keyed_triple(api, url, body, changed):
    """Send `body` twice and `changed` once under one key."""
    return tuple(api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="d02-once")
                 for payload in (body, body, changed))


def assert_booked_once(first, again, other, *, status=201):
    assert (first.status_code, again.status_code) == (status, status) and first.data == again.data, first.data
    assert REPEAT_HEADER not in first.headers and again.headers[REPEAT_HEADER]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")


def test_closing_a_failed_job_again_writes_nothing():
    from tests.machines.eta_helpers import world as job_world
    from tests.machines.test_persona_fx_machines_board import failed

    w = job_world("d02-close")
    row = failed(w, "Settled", "staff_decide")
    api = authenticated_client(w.staff)
    url = reverse("admin-machine-service-request-close-failed", args=[row.pk])
    first, again = api.post(url, {}, format="json"), api.post(url, {}, format="json")
    assert (first.status_code, again.status_code) == (200, 200), first.data
    assert AuditLog.objects.filter(action="machine_service.failed_closed", target_id=str(row.pk)).count() == 1


def test_typed_usage_replays_one_entry_and_refuses_other_minutes():
    w = world("d02-usage")
    url = reverse("admin-machine-service-printer-typed-manual-usage", args=[w.space.pk])
    body = {"machine_id": w.machine.pk, "duration_minutes": 30, "outcome": "success"}
    answers = keyed_triple(authenticated_client(w.manager), url, body, {**body, "duration_minutes": 45})
    assert_booked_once(*answers)
    assert MachineUsageEntry.objects.filter(machine=w.machine).count() == 1


def test_machine_run_replays_one_log_and_refuses_another_summary():
    w = world("d02-run")
    schedule = MaintenanceSchedule.objects.create(
        machine=w.machine, description="Clean lens", interval_days=7, next_due=date(2099, 1, 1))
    url = reverse("admin-machine-maintenance-run", args=[schedule.pk])
    answers = keyed_triple(authenticated_client(w.manager), url, {"summary": "Cleaned"}, {"summary": "Replaced"})
    assert_booked_once(*answers)
    assert MaintenanceLog.objects.filter(machine=w.machine).count() == 1


def test_room_run_replays_one_log_and_refuses_another_summary():
    w = world("d02-room")
    schedule = SubjectMaintenanceSchedule.objects.create(
        makerspace=w.space, subject_type="bookable_space", room=w.room, description="Sweep", interval_days=14,
        next_due=date(2099, 1, 1))
    url = reverse("admin-subject-maintenance-run", args=[schedule.pk])
    answers = keyed_triple(authenticated_client(w.manager), url, {"summary": "Swept"}, {"summary": "Mopped"})
    assert_booked_once(*answers)
    assert SubjectMaintenanceLog.objects.filter(schedule=schedule).count() == 1


def test_maintenance_log_replays_one_row_and_refuses_another_summary():
    w = world("d02-log")
    url = reverse("admin-maintenance-log-list-create", args=[w.space.pk, w.machine.pk])
    answers = keyed_triple(authenticated_client(w.manager), url, {"summary": "Oiled"}, {"summary": "Greased"})
    assert_booked_once(*answers)
    assert MaintenanceLog.objects.filter(machine=w.machine).count() == 1


def test_return_replays_once_on_both_routes_and_refuses_another_count(monkeypatch):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: EvidenceValidationResult(size=77, content_type="image/png"))
    space = make_space("d02-return")
    space.enabled_modules = sorted({*space.enabled_modules, "request_workflow", "guest_handover"})
    space.enabled_features = sorted({*space.enabled_features, "loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    staff = make_member("d02-return-sm", space)
    request = make_issued_request(space, staff, [(make_product(space, total_quantity=10, available_quantity=10), 5)])
    item = request.items.get()
    body = {"evidence_id": make_return_evidence(space, staff).pk, "remark": "ok",
            "box_code": request.assigned_box.code, "resolutions": [{"item_id": item.pk, "returned": 2}]}
    api = authenticated_client(staff)

    def send(route, payload):
        url = reverse(f"hardware_requests:{route}", args=[request.pk])
        return api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="d02-once")

    first, again = send("request-return", body), send("guest-admin-request-return", body)
    assert (first.status_code, again.status_code) == (200, 200), (first.data, again.data)
    other = send("request-return", {**body, "resolutions": [{"item_id": item.pk, "returned": 3}]})
    assert other.status_code == 409, other.data
    item.refresh_from_db()
    assert item.returned_quantity == 2 and ReturnEvent.objects.filter(request=request).count() == 1


def test_kiosk_return_replays_once_and_refuses_another_count(settings, monkeypatch):
    from cryptography.fernet import Fernet
    from tests.hardware_requests.test_kiosk_online import ORIGIN, kiosk_space, leased, make_staff

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: EvidenceValidationResult(size=77, content_type="image/png"))
    space = kiosk_space("d02-kiosk")
    staff = make_staff(space)
    client, token, headers, _station = leased(space, staff)
    request = make_issued_request(space, staff, [(make_product(space, name="Clamp"), 5)])
    item = request.items.get()
    payload = {"request_id": request.pk, "evidence_id": make_return_evidence(space, staff).pk, "remark": "ok",
               "box_code": request.assigned_box.code, "resolutions": [{"item_id": item.pk, "returned": 2}],
               "kit_checklist": []}

    def send(values):
        return client.post(reverse("kiosk-station-command-online", kwargs={"public_token": token}),
                           {"version": 1, "kind": "reviewed_return", "payload": values},
                           format="json", HTTP_IDEMPOTENCY_KEY="d02-once", **headers)

    first, again = send(payload), send(payload)
    assert (first.status_code, again.status_code) == (200, 200), (first.data, again.data)
    other = send({**payload, "resolutions": [{"item_id": item.pk, "returned": 3}]})
    assert other.status_code == 409, other.data
    item.refresh_from_db()
    assert item.returned_quantity == 2
