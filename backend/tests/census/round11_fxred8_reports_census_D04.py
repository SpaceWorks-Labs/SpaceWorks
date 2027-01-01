"""Prepared report expiry is half-open and the cleanup grace is elapsed time."""
from datetime import timedelta
from types import SimpleNamespace

from django.urls import reverse
from tests.census.inventory_census_D07 import answer
from tests.census.scenarios_census_D04 import EDGE, key


def report_world(case, patch):
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import live_space

    from apps.operations import report_export_jobs, views_report_export_jobs
    from tests.return_helpers import authenticated_client, make_product

    space = live_space("d04-prepared-report", {"reports"})
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    actor = make_staff(space, username="d04-prepared-report-owner")
    client = authenticated_client(actor)
    make_product(space, "Prepared report item")
    clock = SimpleNamespace(now=lambda: case.now)
    patch.setattr(report_export_jobs, "timezone", clock)
    patch.setattr(views_report_export_jobs, "timezone", clock)
    patch.setattr(views_report_export_jobs, "dispatch", lambda *args: None)
    return space, actor, client, clock


def queue_and_lookup(case, patch):
    from apps.operations.models_report_exports import ReportExportJob

    from apps.audit.models import AuditLog
    from apps.operations.models_report_schedules import ReportFileCleanup

    space, actor, client, clock = report_world(case, patch)
    report = "recently-added"
    url = reverse("report-export-job", args=[space.pk, report])
    first = client.post(url)
    assert answer(first) == (202, None)
    job = ReportExportJob.objects.get(makerspace=space, requested_by=actor)
    expiry = case.now + timedelta(hours=1)
    assert (str(job.pk), job.status, job.expires_at) == (str(first.data["id"]), "queued", expiry)
    cleanup = ReportFileCleanup.objects.get(object_key=job.object_key)
    assert (cleanup.source_makerspace_id, cleanup.next_attempt_at) == (space.pk, expiry + timedelta(minutes=20))
    detail = reverse("report-export-job-detail", args=[space.pk, report, job.pk])

    for at, live in ((expiry - EDGE, True), (expiry, False), (expiry + EDGE, False)):
        clock.now = lambda at=at: at
        listed = client.get(url)
        looked_up = client.get(detail)
        assert answer(listed) == (200, None)
        assert listed.data == {"results": [first.data] if live else []}
        assert answer(looked_up) == ((200, None) if live else (404, "not_found"))
        if live:
            assert looked_up.data == first.data
            retry = client.post(url)
            assert answer(retry) == (202, None)
            assert retry.data == first.data
    assert ReportExportJob.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(target_id=str(job.pk), action="report.export_queued").count() == 1

    clock.now = lambda: expiry
    next_job = client.post(url)
    assert answer(next_job) == (202, None)
    replacement = ReportExportJob.objects.exclude(pk=job.pk).get(makerspace=space, requested_by=actor)
    assert (str(replacement.pk), replacement.expires_at) == (
        str(next_job.data["id"]), expiry + timedelta(hours=1))


def sweep_and_render(case, patch):
    from apps.operations.models_report_exports import ReportExportJob

    from apps.audit.models import AuditLog
    from apps.operations import report_delivery_retention, report_export_jobs
    from apps.operations.models_report_schedules import ReportFileCleanup

    space, actor, client, clock = report_world(case, patch)
    files = {}
    patch.setattr(report_export_jobs, "store_report_stream",
                  lambda key, file, fmt: files.setdefault(key, file.read()))
    created = client.post(reverse("report-export-job", args=[space.pk, "recently-added"]))
    assert answer(created) == (202, None)
    job = ReportExportJob.objects.get(makerspace=space, requested_by=actor)
    expiry = job.expires_at

    clock.now = lambda: expiry - EDGE
    report_export_jobs.sweep_export_jobs(clock.now())
    job.refresh_from_db()
    assert (job.status, job.failure_code, job.size_bytes) == ("ready", "", len(files[job.object_key]))
    assert b"Prepared report item" in files[job.object_key]

    clock.now = lambda: expiry
    report_export_jobs.sweep_export_jobs(clock.now())
    assert not ReportExportJob.objects.filter(pk=job.pk).exists()
    assert job.object_key in files  # Retention deletes bytes after the separate cleanup grace.
    assert ReportFileCleanup.objects.get(object_key=job.object_key).next_attempt_at == expiry + timedelta(minutes=20)
    assert list(AuditLog.objects.filter(makerspace=space, target_id=str(job.pk)).order_by("pk")
                .values_list("action", flat=True)) == [
        "report.export_queued", "report.export_ready", "report.export_expired",
    ]

    receipt = ReportFileCleanup.objects.get(object_key=job.object_key)
    due = expiry + timedelta(minutes=20)
    calls = []

    def delete(object_key):
        calls.append(object_key)
        if len(calls) == 1:
            return False
        return files.pop(object_key) is not None

    report_delivery_retention.sweep_report_files(due - EDGE, delete_object=delete)
    assert calls == []
    report_delivery_retention.sweep_report_files(due, delete_object=delete)
    receipt.refresh_from_db()
    retry = due + timedelta(minutes=15)
    assert (receipt.next_attempt_at, calls) == (retry, [job.object_key])
    assert job.object_key in files
    report_delivery_retention.sweep_report_files(retry - EDGE, delete_object=delete)
    assert calls == [job.object_key]
    report_delivery_retention.sweep_report_files(retry, delete_object=delete)
    assert calls == [job.object_key, job.object_key]
    assert job.object_key not in files
    assert not ReportFileCleanup.objects.filter(pk=receipt.pk).exists()
    assert list(AuditLog.objects.filter(makerspace=space, target_id=str(receipt.pk), action__in=[
        "report_schedule.file_cleanup_failed", "report_schedule.file_removed",
    ]).order_by("pk").values_list("action", flat=True)) == [
        "report_schedule.file_cleanup_failed", "report_schedule.file_removed",
    ]


def render_crosses_expiry(case, patch):
    from unittest.mock import Mock

    from apps.operations.models_report_exports import ReportExportJob

    from apps.audit.models import AuditLog
    from apps.operations import report_export_jobs
    from apps.operations.models_report_schedules import ReportFileCleanup

    space, actor, client, clock = report_world(case, patch)
    created = client.post(reverse("report-export-job", args=[space.pk, "recently-added"]))
    assert answer(created) == (202, None)
    job = ReportExportJob.objects.get(makerspace=space, requested_by=actor)
    store = Mock()
    patch.setattr(report_export_jobs, "store_report_stream", store)
    expires = job.expires_at
    # Claim, the render's own check, the recheck under the row lock, and the stamp on the file's removal.
    moments = (expires - EDGE, expires, expires, expires)
    clock.now = Mock(side_effect=moments)
    report_export_jobs.run_export_job(job.pk)
    store.assert_not_called()
    assert clock.now.call_count == len(moments)
    job.refresh_from_db()
    # Expired while it was built (decision 2219): the job is never made ready, the expiry sweep takes it,
    # and whatever may have been uploaded is due for removal at once.
    assert (job.status, job.failure_code, job.size_bytes) == ("queued", "", 0)
    assert not AuditLog.objects.filter(makerspace=space, target_id=str(job.pk), action="report.export_ready").exists()
    assert ReportFileCleanup.objects.get(object_key=job.object_key).next_attempt_at == expires


CASES = {
    key("operations.report_export_jobs", "enqueue"): queue_and_lookup,
    key("operations.views_report_export_jobs", "ReportExportJobCreateView.get"): queue_and_lookup,
    key("operations.views_report_export_jobs", "_owned_job"): queue_and_lookup,
    key("operations.report_export_jobs", "_run_locked_export"): sweep_and_render,
    key("operations.report_export_jobs", "sweep_export_jobs"): sweep_and_render,
    key("operations.report_export_jobs", "_write_export"): render_crosses_expiry,
    key("operations.report_delivery_retention", "sweep_report_files"): sweep_and_render,
    key("operations.report_delivery_retention", "_finish_cleanup"): sweep_and_render,
}
TRANSACTIONAL_CASES = set(CASES)
