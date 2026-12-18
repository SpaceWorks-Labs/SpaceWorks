"""Backend R1 finding 6: committed claims/attachments retain pending effects."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import close_old_connections, connection, connections

from apps.audit.models import AuditLog
from apps.devices import services_integration_reports as reports
from apps.devices.models import PrinterJob
from apps.devices.principal import DevicePrincipal
from apps.devices.report_replay import INTEGRATION_ACK_PENDING
from apps.devices.serializers_integrations import JobReportSerializer
from apps.devices.services_printer_reports import claim_result
from apps.machines.models import MachineSession
from tests.devices.sim_agent import integrated_case, started_request
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices,
              pytest.mark.area_machine_service, pytest.mark.area_machines, pytest.mark.area_audit]


def setup(slug):
    case = integrated_case(slug, auto=True)
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    return case, started_request(case), DevicePrincipal.from_device(case["device"])


def terminal():
    return {"event": "completed", "external_job_id": "r1-run", "operation_id": str(uuid4()),
            "actual_minutes": 12, "consumptions": []}


def serializer(body):
    value = JobReportSerializer(data=body)
    value.is_valid(raise_exception=True)
    return value


def applied(row):
    return AuditLog.objects.filter(action="machine_service.agent_report_applied",
        makerspace_id=row.makerspace_id, meta__service_request_id=row.pk).order_by("pk")


def assert_replay_inert(principal, row, body, job):
    before = list(AuditLog.objects.values_list("pk", flat=True))
    with no_writes():
        replay = reports.report_job(principal, row.pk, serializer(body))
    assert replay.pk == job.pk
    assert list(AuditLog.objects.values_list("pk", flat=True)) == before


def test_retry_after_committed_claim_finishes_application_session_and_audit_once():
    case, row, principal = setup("r1-after-claim")
    started = case["agent"].report(row.pk, event="started", external_job_id="r1-run")
    assert (started.status_code, started.data.get("code")) == (200, None)
    job = PrinterJob.objects.get(pk=started.data["id"])
    body = terminal()
    claimed, changed = claim_result(principal, job.pk, serializer(body).result_payload(), pending_ack=INTEGRATION_ACK_PENDING)
    assert (claimed.state, changed) == ("reported", True)
    assert list(applied(row).values_list("meta__event", flat=True)) == ["started"]
    assert MachineSession.objects.get(service_request=row, source="device").ended_at is None
    response = case["agent"].report(row.pk, **body)
    assert (response.status_code, response.data.get("code"), response.data["state"]) == (200, None, "applied")
    row.refresh_from_db()
    session = MachineSession.objects.get(service_request=row, source="device")
    assert (row.status, row.actual_minutes) == ("completed", 12)
    assert session.ended_at is not None
    assert list(applied(row).values_list("meta__event", flat=True)) == ["started", "completed"]
    assert AuditLog.objects.filter(action="machine_service.completed", target_id=str(row.pk)).count() == 1
    assert_replay_inert(principal, row, body, job)


def test_retry_after_committed_attach_recovers_the_missing_session_and_integration_audit():
    _, row, principal = setup("r1-after-attach")
    # Simulate the old crash window: the attachment committed, integration work did not.
    job = reports._attach(principal, row.pk, "r1-run")
    assert (job.service_request_id, job.external_job_id, job.state) == (row.pk, "r1-run", "awaiting")
    assert applied(row).count() == 0
    assert MachineSession.objects.filter(service_request=row).count() == 0
    body = {"event": "started", "external_job_id": "r1-run"}
    result = reports.report_job(principal, row.pk, serializer(body))
    assert (result.pk, result.state) == (job.pk, "awaiting")
    assert list(applied(row).values_list("meta__event", flat=True)) == ["started"]
    assert MachineSession.objects.filter(service_request=row, source="device", ended_at__isnull=True).count() == 1
    assert AuditLog.objects.filter(action="machine_session.started", makerspace_id=row.makerspace_id).count() == 1
    assert_replay_inert(principal, row, body, job)


def test_session_failure_rolls_back_application_and_receipt_but_keeps_the_claim(monkeypatch):
    from apps.machines import sessions_device
    case, row, principal = setup("r1-pending-session")
    assert case["agent"].report(row.pk, event="started", external_job_id="r1-run").status_code == 200
    body = terminal()
    with monkeypatch.context() as scoped:
        def interrupted(_job):
            raise RuntimeError("interrupted session completion")
        scoped.setattr(sessions_device, "_close", interrupted)
        with pytest.raises(RuntimeError, match="interrupted session completion"):
            reports.report_job(principal, row.pk, serializer(body))
    job = PrinterJob.objects.get(service_request=row)
    row.refresh_from_db()
    assert (job.state, row.status) == ("reported", "in_progress")
    assert job.reported_at is not None
    assert AuditLog.objects.filter(action="machine_service.agent_report_refused",
        makerspace_id=row.makerspace_id, meta__service_request_id=row.pk).count() == 1
    assert list(applied(row).values_list("meta__event", flat=True)) == ["started"]
    assert MachineSession.objects.get(service_request=row, source="device").ended_at is None
    job = reports.report_job(principal, row.pk, serializer(body))
    assert job.state == "applied"
    assert MachineSession.objects.get(service_request=row, source="device").ended_at is not None
    assert AuditLog.objects.filter(action="machine_service.completed", target_id=str(row.pk)).count() == 1
    assert list(applied(row).values_list("meta__event", flat=True)) == ["started", "completed"]
    assert_replay_inert(principal, row, body, job)


@pytest.mark.parametrize("pending", ["attach", "claim"])
def test_concurrent_pending_retries_finish_each_effect_once(pending):
    case, row, principal = setup("r1-concurrent-" + pending)
    body = {"event": "started", "external_job_id": "r1-run"}
    if pending == "attach":
        job = reports._attach(principal, row.pk, "r1-run")
    else:
        first = case["agent"].report(row.pk, **body)
        assert (first.status_code, first.data.get("code")) == (200, None)
        job = PrinterJob.objects.get(pk=first.data["id"])
        body = terminal()
        claimed, changed = claim_result(principal, job.pk, serializer(body).result_payload(),
                                        pending_ack=INTEGRATION_ACK_PENDING)
        assert (claimed.state, changed) == ("reported", True)
    barrier = Barrier(2)

    def retry():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SET statement_timeout = '20s'")
            barrier.wait(timeout=10)
            return reports.report_job(principal, row.pk, serializer(body)).pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(retry) for _ in range(2)]
        assert [future.result(timeout=40) for future in futures] == [job.pk, job.pk]
    assert list(applied(row).values_list("meta__event", flat=True)) == (
        ["started"] if pending == "attach" else ["started", "completed"])
    sessions = MachineSession.objects.filter(service_request=row, source="device")
    assert sessions.count() == 1
    assert (sessions.get().ended_at is None) is (pending == "attach")
    assert_replay_inert(principal, row, body, job)
