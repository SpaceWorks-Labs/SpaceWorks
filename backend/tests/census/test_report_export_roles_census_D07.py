"""Role authority at the report queue and each of its download entry points."""
import csv
from datetime import timedelta
from functools import partial
from io import StringIO
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from apps.operations.models_report_exports import ReportExportJob
from apps.operations.report_download_ticket import ReportDownloadToken
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import MISSING, answer, clients_for
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import STORED
from tests.fork_parity.test_lim_h2_report_exports import _render, _stream
from tests.fork_parity.test_lim_h2_report_exports import storage as storage  # noqa: PLC0414
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

from apps.accounts.tokens import SpaceWorksAccessToken
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_reports]

ESTIMATE = "report-export-estimate"
JOBS = "report-export-job"
DETAIL = "report-export-job-detail"
TICKET = "report-export-job-ticket"
DOWNLOAD = "report-export-job-download"
REPORT_ROLE_CASES = {
    (ESTIMATE, "GET"), (JOBS, "GET"), (JOBS, "POST"), (DETAIL, "GET"),
    (TICKET, "POST"), (DOWNLOAD, "GET"), (DOWNLOAD, "POST"),
}
KEY = "recently-added"
REPORT_ROLES = {"space_manager", "inventory_manager"}


def report_url(route, space, job_id=None):
    args = [space.pk, KEY]
    if job_id is not None:
        args.append(job_id)
    return reverse(route, args=args)


def redeem(browser, url, ticket):
    return APIClient().post(url, urlencode({"ticket": ticket}),
                            content_type="application/x-www-form-urlencoded",
                            HTTP_ORIGIN=browser._credentials["HTTP_ORIGIN"])


def ticket_for(browser, path):
    auth = SpaceWorksAccessToken(browser._credentials["HTTP_AUTHORIZATION"].removeprefix("Bearer "))
    return ReportDownloadToken.for_path(auth, path)


def refused(route, call, expected):
    with no_domain_writes(route_name=route):
        response = call()
        assert answer(response) == expected, response.data
    return response


def assert_export(response, job, storage, product):
    payload = _stream(response, "text/csv")
    assert payload == storage[job.object_key]
    provenance, table = payload.decode().split("\r\n", 1)
    assert f"makerspace_id={job.makerspace_id}" in provenance
    assert [row["product_name"] for row in csv.DictReader(StringIO(table))] == [product.name]


@pytest.mark.parametrize("role", sorted(STORED))
def test_report_export_roles_recheck_the_live_action_and_own_the_job(role, storage):
    space = live_space("d07-report-export", MODULE_KEYS)
    if role == "member":
        actor = community_member(space, "report-member").user
    else:
        actor = staff_account(space, "d07-report-actor", role)
    transports = clients_for(actor, space)
    browser, native = transports["browser"], transports["native"]
    product = make_product(space, "D07 visible export row")
    estimate, jobs = report_url(ESTIMATE, space), report_url(JOBS, space)

    if role not in REPORT_ROLES:
        no_access = (403, "permission_denied")
        for client in (browser, native):
            refused(ESTIMATE, partial(client.get, estimate), no_access)
            refused(JOBS, partial(client.get, jobs), no_access)
            refused(JOBS, partial(client.post, jobs), no_access)

        # An owned job and a valid ticket can survive a change of staff authority.
        # Seed that pre-existing state, then exercise the normal live admission.
        job_id = uuid4()
        download = report_url(DOWNLOAD, space, job_id)
        token = ticket_for(browser, download)
        job = ReportExportJob.objects.create(
            id=job_id, makerspace=space, requested_by=actor, report_key=KEY,
            parameters={"format": "csv"}, object_key=f"reports/d07/{job_id}",
            status="ready", expires_at=timezone.now() + timedelta(hours=1),
            download_tickets={token["jti"]: token["exp"]},
        )
        refused(DETAIL, lambda: browser.get(report_url(DETAIL, space, job_id)), no_access)
        refused(TICKET, lambda: browser.post(report_url(TICKET, space, job_id)), no_access)
        refused(DOWNLOAD, lambda: browser.get(download), no_access)
        refused(DOWNLOAD, lambda: redeem(browser, download, str(token)), no_access)
        job.refresh_from_db()
        assert job.download_tickets == {token["jti"]: token["exp"]}
        assert not AuditLog.objects.filter(target_id=str(job_id), action__startswith="report.").exists()
        return

    for client, available in ((browser, True), (native, False)):
        estimated = client.get(estimate)
        assert answer(estimated) == (200, None)
        assert estimated.data == {"row_count": 1, "at_least": False, "background_available": available}
    session_only = (403, "report_export_job_scope")
    refused(JOBS, lambda: native.get(jobs), session_only)
    refused(JOBS, lambda: native.post(jobs), session_only)
    queued = browser.post(jobs)
    assert answer(queued) == (202, None)
    job = ReportExportJob.objects.get(makerspace=space, requested_by=actor)
    assert (str(job.pk), job.status, job.report_key) == (str(queued.data["id"]), "queued", KEY)
    listed = browser.get(jobs)
    assert answer(listed) == (200, None)
    assert listed.data == {"results": [queued.data]}

    job = _render(job.pk)
    detail, ticket, download = (report_url(route, space, job.pk) for route in (DETAIL, TICKET, DOWNLOAD))
    refused(DETAIL, lambda: native.get(detail), session_only)
    refused(TICKET, lambda: native.post(ticket), session_only)
    refused(DOWNLOAD, lambda: native.get(download), session_only)
    ready = browser.get(detail)
    assert answer(ready) == (200, None)
    assert (str(ready.data["id"]), ready.data["status"], ready.data["failure_code"]) == (str(job.pk), "ready", "")

    colleague = clients_for(staff_account(space, "d07-report-colleague", "inventory_manager"), space)["browser"]
    for route, call in ((DETAIL, colleague.get), (TICKET, colleague.post), (DOWNLOAD, colleague.get)):
        foreign = refused(route, partial(call, report_url(route, space, job.pk)), (404, "not_found"))
        missing = refused(route, partial(call, report_url(route, space, uuid4())), (404, "not_found"))
        assert foreign.json() == missing.json()
    missing_download = report_url(DOWNLOAD, space, uuid4())
    hidden = refused(DOWNLOAD, lambda: redeem(colleague, download, str(ticket_for(colleague, download))),
                     (404, "not_found"))
    missing = refused(DOWNLOAD, lambda: redeem(colleague, missing_download, str(ticket_for(colleague, missing_download))),
                      (404, "not_found"))
    assert hidden.data == missing.data
    assert_export(browser.get(download), job, storage, product)

    issued = browser.post(ticket)
    assert answer(issued) == (200, None)
    assert set(issued.data) == {"ticket"}
    refused(DOWNLOAD, lambda: redeem(browser, missing_download, issued.data["ticket"]),
            (401, "report_download_ticket_invalid"))
    assert_export(redeem(browser, download, issued.data["ticket"]), job, storage, product)
    refused(DOWNLOAD, lambda: redeem(browser, download, issued.data["ticket"]),
            (401, "report_download_ticket_invalid"))
    job.refresh_from_db()
    assert job.download_tickets == {}
    assert list(AuditLog.objects.filter(makerspace=space, actor=actor, target_id=str(job.pk))
                .order_by("pk").values_list("action", flat=True)) == [
        "report.export_queued", "report.downloaded", "report.export_download_authorized", "report.downloaded",
    ]

    # An issued ticket must still undergo live tenant admission when the browser redeems it.
    issued_before_archive = browser.post(ticket)
    assert answer(issued_before_archive) == (200, None)
    job.refresh_from_db()
    retained_tickets = job.download_tickets.copy()
    absent_space = Makerspace(pk=MISSING)
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    for route, call, job_id in ((ESTIMATE, browser.get, None), (JOBS, browser.get, None),
                                (JOBS, browser.post, None), (DETAIL, browser.get, job.pk),
                                (TICKET, browser.post, job.pk), (DOWNLOAD, browser.get, job.pk)):
        archived_path = report_url(route, space, job_id)
        absent_path = report_url(route, absent_space, job_id)
        archived = refused(route, partial(call, archived_path), (404, "not_found"))
        absent = refused(route, partial(call, absent_path), (404, "not_found"))
        assert archived.data == absent.data
    absent_path = report_url(DOWNLOAD, absent_space, job.pk)
    archived = refused(DOWNLOAD, partial(redeem, browser, download, issued_before_archive.data["ticket"]),
                       (404, "not_found"))
    absent = refused(DOWNLOAD, partial(redeem, browser, absent_path, str(ticket_for(browser, absent_path))),
                     (404, "not_found"))
    assert archived.data == absent.data
    job.refresh_from_db()
    assert job.download_tickets == retained_tickets
