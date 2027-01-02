"""Prepared report ticket and worker forwarding boundaries."""
from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace as NS
from unittest.mock import Mock
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def receipt(case, patch):
    from apps.operations import views_report_export_jobs as views

    user, end = object(), case.bounds[1]
    request = NS(user=user, auth=object(), path="/download-ticket")
    job = NS(download_tickets={}, save=Mock(), parameters={"format": "csv"}, object_key="proof.csv", size_bytes=5)

    @contextmanager
    def authorized(req, space_id, report, job_id):
        assert (req, space_id, report, job_id) == (request, None, "recently-added", 7)
        yield None, job

    patch.setattr(views, "_ready_job", authorized)
    patch.setattr(views, "record", Mock())
    return views, request, job, end


def ticket(invoke, case, patch):
    views, request, job, end = receipt(case, patch)
    sign = Mock(return_value={"jti": "new", "exp": end.timestamp() + 60})
    patch.setattr(views.ReportDownloadToken, "for_path", sign)
    quota = Mock()
    patch.setattr(views, "check_extra_quota", quota)
    for at, keys in ((end - EDGE, {"boundary", "new"}), (end, {"new"}), (end + EDGE, {"new"})):
        job.download_tickets = {"boundary": end.timestamp()}
        job.save.reset_mock()
        freeze(patch, at)
        response = invoke(views.ReportExportJobTicketView(), request, "recently-added", 7)
        assert (response.status_code, response.data) == (200, {"ticket": str(sign.return_value)})
        assert set(job.download_tickets) == keys
        assert job.download_tickets["new"] == sign.return_value["exp"]
        job.save.assert_called_once_with(update_fields=["download_tickets"])
    assert sign.call_count == quota.call_count == 3
    sign.assert_called_with(request.auth, "/download")


def download(invoke, case, patch):
    from rest_framework.exceptions import AuthenticationFailed

    views, request, job, end = receipt(case, patch)
    storage = Mock(side_effect=lambda key: BytesIO(b"proof"))
    patch.setattr(views, "open_report_stream", storage)
    view = views.ReportExportJobDownloadView()
    for at in (end - EDGE, end, end + EDGE):
        job.download_tickets = {"boundary": end.timestamp()}
        storage.reset_mock()
        job.save.reset_mock()
        freeze(patch, at)
        if at < end:
            response = invoke(view, request, None, "recently-added", 7, ticket_id="boundary")
            assert (response.status_code, b"".join(response.streaming_content)) == (200, b"proof")
            response.close()
            storage.assert_called_once_with("proof.csv")
            job.save.assert_called_once_with(update_fields=["download_tickets"])
            assert job.download_tickets == {}
            storage.reset_mock()
        with pytest.raises(AuthenticationFailed) as refused:
            invoke(view, request, None, "recently-added", 7, ticket_id="boundary")
        assert (refused.value.status_code, refused.value.get_codes()) == (401, "report_download_ticket_invalid")
        storage.assert_not_called()


def schedule_task(invoke, case, patch):
    from apps.operations import report_export_jobs, tasks_report_schedules

    end = case.bounds[1]
    calls = []
    patch.setattr(report_export_jobs, "sweep_export_jobs", lambda now: calls.append(("exports", now)))
    patch.setattr(tasks_report_schedules, "run_report_schedules", lambda: calls.append(("schedules",)) or {"delivered": 2})
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        calls.clear()
        assert invoke() == {"delivered": 2}
        assert calls == [("exports", at), ("schedules",)]


def render_task(invoke, case, patch):
    from apps.operations import report_export_jobs

    call = Mock()
    patch.setattr(report_export_jobs, "run_export_job", call)
    for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
        call.reset_mock()
        freeze(patch, at)
        assert invoke("d04-job") is None
        call.assert_called_once_with("d04-job")


def delete_schedule(invoke, case, patch):
    from django.test import TestCase

    from apps.operations import report_delivery_retention
    from apps.operations.models_report_schedules import ReportDelivery, ReportFileCleanup, ReportSchedule

    world, end = seed_world(case.now), case.bounds[1]
    run_cleanup = Mock()
    patch.setattr(report_delivery_retention, "_delete_scheduled_files", run_cleanup)
    for at in (end - EDGE, end, end + EDGE):
        schedule = ReportSchedule.objects.create(makerspace=world.space, report_key="recently-added", next_run_at=end)
        report = ReportDelivery.objects.create(schedule=schedule, object_key=f"proof/{uuid4().hex}", status="sent")
        schedule_pk = schedule.pk
        freeze(patch, at)
        run_cleanup.reset_mock()
        with TestCase.captureOnCommitCallbacks(execute=True):
            invoke(world.actor, schedule)
            run_cleanup.assert_not_called()
        assert not ReportSchedule.objects.filter(pk=schedule_pk).exists()
        assert not ReportDelivery.objects.filter(pk=report.pk).exists()
        receipt = ReportFileCleanup.objects.get(object_key=report.object_key)
        assert (receipt.source_makerspace_id, receipt.next_attempt_at) == (world.space.pk, at)
        run_cleanup.assert_called_once_with([receipt.pk])


def queue_expired_file(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.operations.models_report_schedules import ReportDelivery, ReportFileCleanup, ReportSchedule

    world, end = seed_world(case.now), case.bounds[1]
    schedule = ReportSchedule.objects.create(makerspace=world.space, report_key="recently-added", next_run_at=end)
    for at in (end - EDGE, end, end + EDGE):
        delivery = ReportDelivery.objects.create(schedule=schedule, object_key=f"proof/{uuid4().hex}", status="sent")
        invoke(delivery, at)
        invoke(delivery, at + EDGE)
        receipt = ReportFileCleanup.objects.get(object_key=delivery.object_key)
        assert (receipt.source_makerspace_id, receipt.next_attempt_at) == (world.space.pk, at)
        assert AuditLog.objects.filter(makerspace=world.space, target_id=str(delivery.pk),
                                       action="report_schedule.file_cleanup_queued").count() == 1


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("operations.views_report_export_jobs", "ReportExportJobTicketView.post", ticket),
        ("operations.views_report_export_jobs", "ReportExportJobDownloadView._download", download),
        ("operations.tasks_report_schedules", "run_report_schedules_task", schedule_task),
        ("operations.tasks_report_schedules", "run_report_export_task", render_task),
        ("operations.report_delivery_retention", "delete_schedule", delete_schedule),
        ("operations.report_delivery_retention", "_queue_expired_file", queue_expired_file),
    )
}
DATABASE_CASES = {
    key("operations.report_delivery_retention", "delete_schedule"),
    key("operations.report_delivery_retention", "_queue_expired_file"),
    key("operations.tasks_report_schedules", "run_report_schedules_task"),
    key("operations.tasks_report_schedules", "run_report_export_task"),
}
