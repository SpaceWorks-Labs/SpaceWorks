import csv
from io import BytesIO, StringIO
from urllib.parse import urlencode

from django.core.cache import cache
from django.urls import resolve, reverse
from openpyxl import load_workbook
import pytest
from rest_framework.test import APIClient

from apps.accounts.tokens import SpaceWorksRefreshToken
from apps.accounts.web_sessions import revoke_session
from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.machines.models import MachineAccessGrant
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
from apps.operations import report_delivery_retention, report_export_jobs, views_report_export_jobs
from apps.operations.models_report_exports import ReportExportJob
from apps.operations.models_report_schedules import ReportFileCleanup
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.operations.booking_report_helpers import fixture as booking_world, period
from tests.parity_0120.machine_access.helpers import machine_manager, world
from tests.return_helpers import authenticated_client, make_product, make_user


pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def storage(monkeypatch):
    cache.clear()
    files = {}
    monkeypatch.setattr(views_report_export_jobs, "dispatch", lambda *args: None)
    monkeypatch.setattr(report_export_jobs, "store_report_stream", lambda key, file, fmt: files.setdefault(key, file.read()))
    monkeypatch.setattr(views_report_export_jobs, "open_report_stream", lambda key: BytesIO(files[key]))
    return files


def _path(key, endpoints, job_id=None):
    suffix = "-aggregate" if len(endpoints) == 1 else ""
    args = endpoints if job_id is None else [*endpoints, job_id]
    return reverse(f"report-export-{key}{suffix}", args=args)


def _queue(client, endpoints, parameters):
    queued = client.post(f"{_path('job', endpoints)}?{urlencode(parameters)}")
    assert (queued.status_code, queued.data.get("status")) == (202, "queued"), queued.data
    return queued.data["id"]


def _render(job_id):
    report_export_jobs.run_export_job(job_id)
    job = ReportExportJob.objects.get(pk=job_id)
    assert (job.status, job.failure_code) == ("ready", "")
    assert job.size_bytes > 0
    return job


def _stream(response, content_type):
    assert (response.status_code, response.streaming) == (200, True)
    assert response["Content-Type"] == content_type
    assert response["Cache-Control"] == "private, no-store"
    payload = b"".join(response.streaming_content)
    assert len(payload) == int(response["Content-Length"])
    return payload


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_aggregate_exports_render_all_eligible_spaces_and_recheck_eligibility(storage, fmt):
    first = live_space("lim-h2b-aggregate-first", MODULE_KEYS)
    second = live_space("lim-h2b-aggregate-second", MODULE_KEYS)
    hidden = live_space("lim-h2b-aggregate-hidden", set(MODULE_KEYS) - {"reports"})
    make_product(first, "First export visible")
    make_product(second, "Second export visible")
    make_product(hidden, "Disabled report space")
    root = make_user("lim-h2b-aggregate-root", role="superadmin", is_staff=True)
    client = authenticated_client(root)
    endpoints = ["recently-added"]
    parameters = {"format": fmt}
    estimate = client.get(_path("estimate", endpoints), parameters)
    assert (estimate.status_code, estimate.data) == (
        200, {"row_count": 2, "at_least": False, "background_available": True},
    )
    staff = authenticated_client(make_staff(first, username="lim-h2b-aggregate-staff"))
    denied = staff.post(f"{_path('job', endpoints)}?format={fmt}")
    assert (denied.status_code, denied.data["code"]) == (403, "permission_denied")

    job = _render(_queue(client, endpoints, parameters))
    assert job.makerspace_id is None and job.object_key.startswith("reports/deployment/")
    assert ReportFileCleanup.objects.get(object_key=job.object_key).source_makerspace_id is None
    download = _path("job-download", endpoints, job.pk)
    response = client.get(download)
    if fmt == "csv":
        header, table = _stream(response, "text/csv").decode().split("\r\n", 1)
        assert "makerspace_id=all" in header
        names = {row["product_name"] for row in csv.DictReader(StringIO(table))}
    else:
        output = _stream(response, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        book = load_workbook(BytesIO(output), read_only=True)
        try:
            header, *rows = book["Report"].values
            names = {row[header.index("product_name")] for row in rows}
            assert dict(book["Provenance"].values)["makerspace_id"] == "all"
        finally:
            book.close()
    assert names == {"First export visible", "Second export visible"}
    assert AuditLog.objects.filter(makerspace__isnull=True, target_id=str(job.pk), action="report.downloaded").count() == 1

    second.enabled_modules.remove("reports")
    second.save(update_fields=["enabled_modules"])
    stale = client.get(download)
    assert (stale.status_code, stale.data["code"]) == (409, "report_export_scope_changed")


def test_role_scoped_audit_file_contains_one_area_and_refuses_a_changed_role(storage):
    space = live_space("lim-h2b-audit-area", MODULE_KEYS)
    actor = make_staff(space, username="lim-h2b-inventory-reader", role_slug="inventory_manager")
    client = authenticated_client(actor)
    record(actor, "inventory.item_created", makerspace=space)
    record(actor, "event.updated", makerspace=space)
    endpoints = [space.pk, "audit-trail"]
    job = _render(_queue(client, endpoints, {"format": "csv"}))
    download = _path("job-download", endpoints, job.pk)
    _, table = _stream(client.get(download), "text/csv").decode().split("\r\n", 1)
    assert {row["action"] for row in csv.DictReader(StringIO(table))} == {"inventory.item_created"}

    event_role = MakerspaceRole.objects.get(makerspace=space, slug="event_manager")
    MakerspaceMembership.staff_tracks.filter(makerspace=space, user=actor).update(assigned_role=event_role)
    stale = client.get(download)
    assert (stale.status_code, stale.data["code"]) == (409, "report_export_scope_changed")


def test_machine_type_scoped_export_rechecks_live_machine_reach(storage):
    w = world("lim-h2b")
    w.space.enabled_modules = sorted(set(w.space.enabled_modules) | {"reports"})
    w.space.save(update_fields=["enabled_modules"])
    actor = machine_manager(w, w.kind)
    client = authenticated_client(actor)
    MachineAccessGrant.objects.create(makerspace=w.space, member=w.member, machine=w.laser)
    MachineAccessGrant.objects.create(makerspace=w.space, member=w.member, machine=w.mill)
    endpoints = [w.space.pk, "machine-access-grants"]
    job = _render(_queue(client, endpoints, {"format": "csv"}))
    download = _path("job-download", endpoints, job.pk)
    _, table = _stream(client.get(download), "text/csv").decode().split("\r\n", 1)
    metrics = {row["metric"]: row["value"] for row in csv.DictReader(StringIO(table))}
    assert metrics["live_grants"] == "1"

    w.laser.machine_type = w.other
    w.laser.save(update_fields=["machine_type"])
    stale = client.get(download)
    assert (stale.status_code, stale.data["code"]) == (409, "report_export_scope_changed")


def test_booking_manager_queues_a_subject_pdf_and_streams_the_private_file(storage):
    space, actor, _, resource, *_ = booking_world("lim-h2b-booking-pdf")
    client = authenticated_client(actor)
    endpoints = [space.pk, "booking-resource-utilization-pdf"]
    parameters = {**period(resource), "format": "pdf"}
    estimated = client.get(_path("estimate", endpoints), parameters)
    assert (estimated.status_code, estimated.data) == (
        200, {"row_count": 1, "at_least": False, "background_available": True},
    )
    job = _render(_queue(client, endpoints, parameters))
    response = client.get(_path("job-download", endpoints, job.pk))
    assert _stream(response, "application/pdf").startswith(b"%PDF-")
    assert response["Content-Disposition"].endswith('filename="booking-resource-utilization-pdf.pdf"')
    assert AuditLog.objects.filter(makerspace=space, action="report.downloaded", target_id=str(job.pk),
                                   meta__format="pdf").count() == 1


def test_browser_attachment_ticket_is_one_use_and_follows_session_revocation(storage, settings):
    space = live_space("lim-h2b-browser-export", MODULE_KEYS)
    root = make_user("lim-h2b-browser-root", role="superadmin", is_staff=True)
    access = SpaceWorksRefreshToken.for_user(root).access_token
    client = APIClient()
    navigation = APIClient()
    origin = {"HTTP_ORIGIN": settings.PLATFORM_STAFF_ORIGINS[0]} if settings.PLATFORM_STAFF_ORIGINS else {}
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", **origin)
    endpoints = ["recently-added"]
    job = _render(_queue(client, endpoints, {"format": "csv"}))
    ticket_path = _path("job-ticket", endpoints, job.pk)
    download_path = _path("job-download", endpoints, job.pk)

    def issue():
        response = client.post(ticket_path)
        assert (response.status_code, response["Cache-Control"]) == (200, "private, no-store")
        return response.data["ticket"]

    def navigate(ticket):
        return navigation.post(download_path, urlencode({"ticket": ticket}),
                               content_type="application/x-www-form-urlencoded", **origin)

    ticket = issue()
    bearer = navigation.get(download_path, HTTP_AUTHORIZATION=f"Bearer {ticket}", **origin)
    assert (bearer.status_code, bearer.data["code"]) == (401, "token_not_valid")
    assert _stream(navigate(ticket), "text/csv")
    replay = navigate(ticket)
    assert (replay.status_code, replay.data["code"]) == (401, "report_download_ticket_invalid")
    revoked_ticket = issue()
    revoke_session(root, access["sid"])
    revoked = navigate(revoked_ticket)
    assert (revoked.status_code, revoked.data["code"]) == (401, "session_revoked")


def test_expired_aggregate_file_and_job_are_swept_from_the_deployment(storage):
    root = make_user("lim-h2b-retention-root", role="superadmin", is_staff=True)
    endpoints = ["recently-added"]
    client = authenticated_client(root)
    job = _render(_queue(client, endpoints, {"format": "csv"}))
    cleanup = ReportFileCleanup.objects.get(object_key=job.object_key)
    assert cleanup.source_makerspace_id is None
    report_export_jobs.sweep_export_jobs(cleanup.next_attempt_at)
    report_delivery_retention.sweep_report_files(cleanup.next_attempt_at, delete_object=lambda key: storage.pop(key) is not None)
    assert not ReportExportJob.objects.filter(pk=job.pk).exists()
    assert not ReportFileCleanup.objects.filter(pk=cleanup.pk).exists()
    assert job.object_key not in storage
    assert AuditLog.objects.filter(makerspace__isnull=True, action="report.export_expired", target_id=str(job.pk)).count() == 1


def test_quiz_routes_and_report_owner_are_registered_for_framework_checks():
    from apps.accounts.delegated_routes import MEMBERSHIP_ONLY, route_class
    from apps.accounts.merge_registry import KEEP_ON_SHELL, disposition_for
    from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
    from apps.tenant_migration.http_tenant_registry import tenant_route

    machine = "admin-machine-required-quiz"
    path = resolve(reverse(machine, args=[1])).route
    assert route_class(machine) == route_class("admin-quiz-attempts-export") == MEMBERSHIP_ONLY
    assert MODEL_LOOKUPS[machine] == ("machines.Machine", "makerspace_id")
    for method in ("GET", "HEAD", "PATCH"):
        owner = tenant_route(path, machine, method)
        assert (owner.resolver, owner.selector) == ("object", ("pk", "machines.Machine", "pk", "makerspace_id"))
    assert disposition_for("operations.ReportExportJob", "requested_by") == KEEP_ON_SHELL
