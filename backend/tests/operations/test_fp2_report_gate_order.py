from dataclasses import replace

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import live_space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("route", ["analytics-generic", "report-export"])
@pytest.mark.parametrize("role", ["inventory_manager", "event_manager"])
@pytest.mark.parametrize("source_on", [False, True])
def test_report_source_module_precedes_missing_action(route, role, source_on):
    modules = {"reports", "membership", "member_accounts"} if source_on else {"reports"}
    space = live_space("fp2-report-source", modules, set())
    actor = staff_account(space, "fp2-report-staff", role)
    before = AuditLog.objects.count()
    response = authenticated_client(actor).get(reverse(route, args=[space.pk, "membership-growth"]))
    expected = (403, "permission_denied") if source_on else (404, "module_disabled")
    assert (response.status_code, response.json()["code"]) == expected
    if not source_on:
        assert response.json()["module"] == "membership"
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("route", ["analytics-generic", "report-export"])
def test_report_required_feature_precedes_missing_action(route):
    space = live_space("fp2-report-feature", {"reports", "events"}, set())
    actor = staff_account(space, "fp2-report-staff", "inventory_manager")
    before = AuditLog.objects.count()
    response = authenticated_client(actor).get(reverse(route, args=[space.pk, "event-registrations"]))
    assert (response.status_code, response.json()["code"], response.json()["feature"]) == (
        404, "feature_disabled", "reports.event_exports",
    )
    assert AuditLog.objects.count() == before


def test_reports_off_precedes_schedule_action_refusal():
    space = live_space("fp2-reports-off", set(), set())
    actor = staff_account(space, "fp2-schedule-staff", "handover")
    before = AuditLog.objects.count(), ReportSchedule.objects.count()
    response = authenticated_client(actor).get(reverse("report-schedules", args=[space.pk]))
    assert (response.status_code, response.json()["code"], response.json()["module"]) == (
        404, "module_disabled", "reports",
    )
    assert (AuditLog.objects.count(), ReportSchedule.objects.count()) == before


def test_pdf_without_renderer_is_refused_without_download_audit(monkeypatch):
    space = live_space("fp2-report-pdf", {"reports", "membership", "member_accounts"}, set())
    actor = staff_account(space, "fp2-report-manager", "space_manager")
    definition = replace(REPORT_REGISTRY["membership-growth"], allowed_formats=("pdf",))
    monkeypatch.setitem(REPORT_REGISTRY, definition.key, definition)
    before = AuditLog.objects.count()

    response = authenticated_client(actor).get(reverse("report-export", args=[space.pk, definition.key]), {"format": "pdf"})
    assert (response.status_code, response.data[0].code) == (400, "invalid")
    assert response.json() == ["PDF is unavailable for this report."]
    assert AuditLog.objects.count() == before
