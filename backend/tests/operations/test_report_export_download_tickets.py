from datetime import timedelta
from urllib.parse import urlencode

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.tokens import SpaceWorksRefreshToken
from apps.operations.models_report_exports import ReportExportJob
from tests.fork_parity.test_lim_h2_report_exports import _path, _queue, _render, _stream
from tests.fork_parity.test_lim_h2_report_exports import storage as storage
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_product, make_user


@pytest.mark.django_db
def test_previous_report_export_model_can_insert_and_read_on_the_forward_schema():
    previous = MigrationLoader(connection).project_state([
        ("operations", "0023_report_export_aggregate_and_browser_download"),
    ]).apps.get_model("operations", "ReportExportJob")
    expiry = timezone.now() + timedelta(minutes=10)
    legacy = previous.objects.create(
        report_key="recently-added", object_key="reports/old-image", expires_at=expiry,
    )
    assert previous.objects.get(pk=legacy.pk).download_ticket_id == ""
    assert ReportExportJob.objects.get(pk=legacy.pk).download_tickets == {}
    previous.objects.filter(pk=legacy.pk).update(download_ticket_id="legacy-ticket")
    assert previous.objects.get(pk=legacy.pk).download_ticket_id == "legacy-ticket"

    current = ReportExportJob.objects.create(
        report_key="recently-added", object_key="reports/new-image", expires_at=expiry,
    )
    assert previous.objects.get(pk=current.pk).download_ticket_id is None


@pytest.mark.django_db(transaction=True)
def test_two_tabs_can_each_redeem_their_ticket_for_the_same_prepared_report(storage, settings):
    space = live_space("report-download-two-tabs", MODULE_KEYS)
    make_product(space, "Report item")
    root = make_user("report-download-two-tabs-root", role="superadmin", is_staff=True)
    access = SpaceWorksRefreshToken.for_user(root).access_token
    origins = settings.PLATFORM_STAFF_ORIGINS
    origin = {"HTTP_ORIGIN": origins[0]} if origins else {}
    first_tab = APIClient()
    second_tab = APIClient()
    for tab in (first_tab, second_tab):
        tab.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", **origin)
    endpoints = ["recently-added"]
    job = _render(_queue(first_tab, endpoints, {"format": "csv"}))
    ticket_path = _path("job-ticket", endpoints, job.pk)
    download_path = _path("job-download", endpoints, job.pk)

    # Both tabs obtain a ticket before either worker redeems one.
    tickets = []
    for tab in (first_tab, second_tab):
        response = tab.post(ticket_path)
        assert (response.status_code, response["Cache-Control"]) == (200, "private, no-store")
        tickets.append(response.data["ticket"])
    assert tickets[0] != tickets[1]

    for ticket in tickets:
        worker = APIClient()
        form = urlencode({"ticket": ticket})
        download = worker.post(download_path, form, content_type="application/x-www-form-urlencoded", **origin)
        assert _stream(download, "text/csv") == storage[job.object_key]
        replay = worker.post(download_path, form, content_type="application/x-www-form-urlencoded", **origin)
        assert (replay.status_code, replay.data["code"]) == (401, "report_download_ticket_invalid")
