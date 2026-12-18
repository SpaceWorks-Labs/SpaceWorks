from io import BytesIO

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.operations import report_export_jobs, views_report_export_jobs
from apps.operations.models_report_exports import ReportExportJob
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client


pytestmark = pytest.mark.django_db(transaction=True)


def test_estimate_job_and_stream_reuse_report_filters_and_live_authority(monkeypatch):
    cache.clear()
    space = live_space("lim-h2-report", MODULE_KEYS)
    actor = make_staff(space, username="lim-h2-report-owner")
    client = authenticated_client(actor)
    record(actor, "inventory.item_created", makerspace=space, meta={"marker": "visible report row"})
    record(actor, "inventory.item_edited", makerspace=space, meta={"marker": "excluded report row"})

    endpoints = [space.pk, "audit-trail"]
    params = {"format": "csv", "action": "inventory.item_created"}
    estimate = client.get(reverse("report-export-estimate", args=endpoints), params)
    assert (estimate.status_code, estimate.data) == (
        200, {"row_count": 1, "at_least": False, "background_available": True},
    )
    assert not AuditLog.objects.filter(makerspace=space, action="report.downloaded").exists()

    stored = {}
    monkeypatch.setattr(views_report_export_jobs, "dispatch", lambda *args: None)
    monkeypatch.setattr(report_export_jobs, "store_report_stream", lambda key, file, fmt: stored.setdefault(key, file.read()))
    monkeypatch.setattr(views_report_export_jobs, "open_report_stream", lambda key: BytesIO(stored[key]))
    queued = client.post(reverse("report-export-job", args=endpoints) + "?format=csv&action=inventory.item_created")
    assert queued.status_code == 202 and queued.data["status"] == "queued"
    job_id = queued.data["id"]
    detail = reverse("report-export-job-detail", args=[*endpoints, job_id])
    download = reverse("report-export-job-download", args=[*endpoints, job_id])
    early = client.get(download)
    assert (early.status_code, early.data["code"]) == (409, "report_export_not_ready")
    other = authenticated_client(make_staff(space, username="lim-h2-report-other"))
    hidden = other.get(detail)
    assert (hidden.status_code, hidden.data["code"]) == (404, "not_found")

    report_export_jobs.run_export_job(job_id)
    report_export_jobs.run_export_job(job_id)
    ready = client.get(detail)
    assert ready.status_code == 200 and ready.data["status"] == "ready"
    assert ReportExportJob.objects.get(pk=job_id).size_bytes > 0
    sent = client.get(download)
    assert sent.status_code == 200 and sent.streaming
    report = b"".join(sent.streaming_content)
    assert b"inventory.item_created," in report and b"inventory.item_edited," not in report
    for action in ("report.export_queued", "report.export_ready", "report.downloaded"):
        assert AuditLog.objects.filter(makerspace=space, action=action, target_id=str(job_id)).count() == 1

    space.timezone = "Asia/Kolkata"
    space.save(update_fields=["timezone"])
    stale = client.get(download)
    assert (stale.status_code, stale.data["code"]) == (409, "report_export_scope_changed")

    space.enabled_modules.remove("reports")
    space.save(update_fields=["enabled_modules"])
    denied = client.get(download)
    assert (denied.status_code, denied.data["code"]) == (404, "module_disabled")
