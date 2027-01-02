"""Backend R2 finding 2: pending starts cannot undo completed session effects."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import close_old_connections, connection, connections

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.devices import services_integration_reports as reports
from apps.devices.models import PrinterJob
from apps.devices.principal import DevicePrincipal
from apps.machines.models import MachineSession
from tests.devices.sim_agent import integrated_case, started_request
from tests.devices.test_agent_report_recovery_backend_fix1 import applied, assert_replay_inert, serializer
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices,
              pytest.mark.area_machine_service, pytest.mark.area_machines, pytest.mark.area_audit]


def retained(slug, event="completed", *, sessions=True):
    case = integrated_case(slug, auto=False)
    space = case["space"]
    features = set(space.enabled_features) - {"machines.sessions"}
    if sessions:
        features.add("machines.sessions")
    space.enabled_features = sorted(features)
    space.save(update_fields=["enabled_features"])
    row = started_request(case)
    principal = DevicePrincipal.from_device(case["device"])
    job = reports._attach(principal, row.pk, "r2-run")
    assert (job.service_request_id, job.external_job_id, job.state) == (row.pk, "r2-run", "awaiting")
    assert (applied(row).count(), MachineSession.objects.filter(service_request=row).count()) == (0, 0)
    body = {"event": event, "external_job_id": "r2-run", "operation_id": str(uuid4()),
            "actual_minutes": 12, "consumptions": []}
    if event == "failed":
        body.update(failure_reason="Run interrupted", percent_complete=30)
    return case, row, principal, job, body


def assert_finished(row, event, *, sessions=True):
    row.refresh_from_db()
    assert row.status == "in_progress"  # Auto-apply stays off; staff still decide.
    assert list(applied(row).values_list("meta__event", flat=True)) == ["started", event]
    sessions_query = MachineSession.objects.filter(service_request=row, source="device")
    assert sessions_query.filter(ended_at__isnull=True).count() == 0
    assert sessions_query.count() == int(sessions)
    assert AuditLog.objects.filter(makerspace_id=row.makerspace_id, action="machine_session.started").count() == int(sessions)
    assert AuditLog.objects.filter(makerspace_id=row.makerspace_id, action="machine_session.stopped").count() == int(sessions)
    if sessions:
        session = sessions_query.get()
        assert (session.duration_minutes, session.stop_reason) == (12, "device")
        assert session.ended_at >= session.started_at


@pytest.mark.parametrize("event", ["completed", "failed"])
@pytest.mark.parametrize("sessions", [True, False], ids=["sessions-on", "sessions-off"])
def test_terminal_first_resolves_start_history_and_both_http_retries_are_inert(event, sessions):
    case, row, principal, job, body = retained(f"r2-order-{event}-{sessions}", event, sessions=sessions)
    terminal = case["agent"].report(row.pk, **body)
    assert (terminal.status_code, terminal.data.get("code"), terminal.data["state"]) == (200, None, "needs_review")
    assert_finished(row, event, sessions=sessions)
    before = list(AuditLog.objects.order_by("pk").values())
    session_rows = list(MachineSession.objects.order_by("pk").values())
    start_body = {"event": "started", "external_job_id": "r2-run"}
    for retry_body in (start_body, body, start_body, body):
        with no_writes(http=True):
            response = case["agent"].report(row.pk, **retry_body)
        state = "awaiting" if retry_body["event"] == "started" else "needs_review"
        assert (response.status_code, response.data.get("code"), response.data["id"], response.data["state"]) == (
            200, None, str(job.pk), state)
        if retry_body["event"] == "started":
            assert (response.data["terminal_operation_id"], response.data["reported_at"],
                    response.data["actual_minutes"], response.data["failure_reason"]) == (None, None, None, "")
        else:
            assert response.data == terminal.data
    assert list(AuditLog.objects.order_by("pk").values()) == before
    assert list(MachineSession.objects.order_by("pk").values()) == session_rows
    assert_finished(row, event, sessions=sessions)
    assert_replay_inert(principal, row, body, job)


def test_terminal_first_session_failure_keeps_both_effects_pending_until_retry(monkeypatch):
    _, row, principal, job, body = retained("r2-order-rollback")
    from apps.machines import sessions_device

    def interrupted(_job):
        raise RuntimeError("interrupted terminal-first close")

    with monkeypatch.context() as scoped:
        scoped.setattr(sessions_device, "_close", interrupted)
        with pytest.raises(RuntimeError, match="interrupted terminal-first close"):
            reports.report_job(principal, row.pk, serializer(body))
    job.refresh_from_db()
    assert (job.state, applied(row).count(), MachineSession.objects.filter(service_request=row).count()) == (
        "needs_review", 0, 0)
    assert AuditLog.objects.filter(makerspace_id=row.makerspace_id,
        action="machine_service.agent_report_refused", meta__service_request_id=row.pk).count() == 1
    result = reports.report_job(principal, row.pk, serializer(body))
    assert (result.pk, result.state) == (job.pk, "needs_review")
    assert_finished(row, "completed")
    assert_replay_inert(principal, row, body, job)


def test_legacy_terminal_replay_is_inert_and_explicit_start_recovers_missing_start():
    case, row, principal, job, body = retained("r2-legacy-terminal-receipt")
    from apps.devices.services_printer_reports import claim_result
    job, claimed = claim_result(principal, job.pk, serializer(body).result_payload())
    assert (claimed, job.state) == (True, "needs_review")
    # Reproduce the old terminal-first result without deleting append-only rows.
    record(None, "machine_service.agent_report_applied", makerspace=job.makerspace, target=job, meta={
        "device_id": str(principal.device_id), "service_request_id": row.pk, "event": "completed",
        "printer_job_id": str(job.pk), "job_state": "needs_review",
    })
    terminal_receipt = applied(row).get()
    assert "acknowledgement" not in terminal_receipt.meta
    with no_writes(http=True):
        response = case["agent"].report(row.pk, **body)
    assert (response.status_code, response.data.get("code"), response.data["state"]) == (200, None, "needs_review")
    assert list(applied(row).values_list("pk", flat=True)) == [terminal_receipt.pk]
    assert not MachineSession.objects.filter(service_request=row, source="device").exists()

    start = {"event": "started", "external_job_id": "r2-run"}
    started = case["agent"].report(row.pk, **start)
    assert (started.status_code, started.data.get("code"), started.data["state"]) == (200, None, "awaiting")
    assert list(applied(row).values_list("meta__event", flat=True)) == ["completed", "started"]
    assert applied(row).filter(pk=terminal_receipt.pk).count() == 1
    session = MachineSession.objects.get(service_request=row, source="device")
    assert (session.duration_minutes, session.stop_reason) == (12, "device")
    assert session.ended_at is not None
    assert AuditLog.objects.filter(makerspace_id=row.makerspace_id, action="machine_session.started").count() == 1
    assert AuditLog.objects.filter(makerspace_id=row.makerspace_id, action="machine_session.stopped").count() == 1
    assert_replay_inert(principal, row, body, job)
    assert_replay_inert(principal, row, start, job)


def test_concurrent_terminal_and_start_recovery_finish_history_exactly_once():
    _, row, principal, job, body = retained("r2-order-concurrent")
    barrier = Barrier(2)

    def retry(data):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SET statement_timeout = '20s'")
            barrier.wait(timeout=10)
            return reports.report_job(principal, row.pk, serializer(data)).pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(retry, data) for data in (
            body, {"event": "started", "external_job_id": "r2-run"})]
        assert [future.result(timeout=40) for future in futures] == [job.pk, job.pk]
    assert_finished(row, "completed")
    assert_replay_inert(principal, row, body, job)
