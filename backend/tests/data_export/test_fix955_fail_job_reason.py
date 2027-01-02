"""FIX-955: dispatch failure uses the unclaimed job snapshot as its write fence."""
from pathlib import Path

from apps.data_export.models import DataExportJob

BACKEND = Path(__file__).resolve().parents[2]
def test_failure_matches_the_expected_open_state():
    source = (BACKEND / "apps/data_export/services.py").read_text(encoding="utf-8")
    fence = "queryset.filter(pk=job.pk, makerspace_id=job.makerspace_id, status=job.status).update("
    assert fence in source.split("def _fail_job(", 1)[1].split("\ndef ", 1)[0]
    assert {DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING} <= set(DataExportJob.Status)


def test_the_pending_caller_named_in_the_reason_really_calls_fail_job():
    view = (BACKEND / "apps/tenant_migration/views_admission_export.py").read_text(encoding="utf-8")
    assert "export_services._fail_job(" in view
