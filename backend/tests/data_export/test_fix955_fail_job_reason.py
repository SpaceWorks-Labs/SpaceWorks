"""FIX-955: the D03 exemption reason for ``_fail_job`` names every caller class, and each claim is checkable."""
from pathlib import Path

from apps.data_export.models import DataExportJob
from tests.census.exemptions_f_01_census_D03 import EXEMPTIONS

BACKEND = Path(__file__).resolve().parents[2]
KEY = "apps/data_export/services.py::_fail_job::update#1"


def _reason():
    return next(value for name, value in EXEMPTIONS.items() if name == KEY)[1]


def test_reason_states_the_pending_or_running_filter_that_the_code_uses():
    reason = _reason()
    source = (BACKEND / "apps/data_export/services.py").read_text(encoding="utf-8")
    assert "status__in=(DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING)" in source
    assert "PENDING" in reason and "RUNNING" in reason and "status__in" in reason
    assert {DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING} <= set(DataExportJob.Status)


def test_the_pending_caller_named_in_the_reason_really_calls_fail_job():
    view = (BACKEND / "apps/tenant_migration/views_admission_export.py").read_text(encoding="utf-8")
    assert "views_admission_export.py" in _reason() and "export_services._fail_job(" in view
