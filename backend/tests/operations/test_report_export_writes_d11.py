"""Success and refusals for the report export writes: tenant, platform-tenant and deployment-wide (D11)."""
from datetime import timedelta
from io import BytesIO
from urllib.parse import urlencode

import pytest
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import pii_access
from apps.accounts.models_pii_access import PlatformPiiAccessGrant
from apps.audit.models import AuditLog
from apps.operations import report_export_jobs, views_report_export_jobs
from apps.operations.models_report_exports import ReportExportJob
from apps.operations.report_registry import DEPLOYMENT_AGGREGATE_REPORT_DEFINITIONS
from tests.accounts.account_factories import make_staff
from tests.accounts.superadmin_parity_helpers import bearer
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.r2_superadmin_local.helpers import member, superadmin

pytestmark = pytest.mark.django_db(transaction=True)

SURFACES = {
    "tenant": ("report-export-job", "report-export-job-ticket", "report-export-job-download"),
    "platform": ("platform-tenant-report-job", "platform-tenant-report-ticket", "platform-tenant-report-download"),
    "aggregate": ("report-export-job-aggregate", "report-export-job-ticket-aggregate",
                  "report-export-job-download-aggregate"),
}


def _origin():
    return settings.PLATFORM_STAFF_ORIGINS[0] if settings.PLATFORM_STAFF_ORIGINS else None


def _world(surface, monkeypatch):
    """(space, actor, prefix args of the URL) with storage and the queue kept local."""
    cache.clear()
    stored = {}
    monkeypatch.setattr(views_report_export_jobs, "dispatch", lambda *args: None)
    monkeypatch.setattr(report_export_jobs, "store_report_stream",
                        lambda key, file, fmt: stored.setdefault(key, file.read()))
    monkeypatch.setattr(views_report_export_jobs, "open_report_stream", lambda key: BytesIO(stored[key]))
    space = live_space(f"d11-exp-{surface}", MODULE_KEYS)
    if surface == "tenant":
        return space, make_staff(space, username="d11-exp-owner"), [space.pk, "audit-trail"]
    root = superadmin(f"d11-exp-{surface}-root")
    if surface == "platform":
        PlatformPiiAccessGrant.objects.create(
            actor=root, makerspace=space, reason="D11 export", opened_at=timezone.now(),
            expires_at=timezone.now() + timedelta(hours=1))
        return space, root, [space.pk, "audit-trail"]
    key = next(d.key for d in DEPLOYMENT_AGGREGATE_REPORT_DEFINITIONS if d.exportable)
    return None, root, [key]


def _client(user):
    return bearer(user, origin=_origin() if user.is_superuser else None)


def _queue(client, surface, args):
    return client.post(reverse(SURFACES[surface][0], args=args) + "?format=csv")


@pytest.mark.parametrize("surface", list(SURFACES))
def test_an_export_is_queued_ticketed_and_downloaded_once(surface, monkeypatch):
    space, actor, args = _world(surface, monkeypatch)
    client = _client(actor)
    queued = _queue(client, surface, args)
    assert queued.status_code == 202, queued.data
    job_id = queued.data["id"]
    assert ReportExportJob.objects.get(pk=job_id).requested_by == actor
    report_export_jobs.run_export_job(job_id)

    _, ticket_name, download_name = SURFACES[surface]
    ticket = client.post(reverse(ticket_name, args=[*args, job_id]))
    assert ticket.status_code == 200, ticket.data
    assert set(ticket.data) == {"ticket"}
    assert len(ReportExportJob.objects.get(pk=job_id).download_tickets) == 1

    browser = APIClient(**({"HTTP_ORIGIN": _origin()} if actor.is_superuser and _origin() else {}))
    url = reverse(download_name, args=[*args, job_id])
    form = urlencode({"ticket": ticket.data["ticket"]})
    sent = browser.post(url, form, content_type="application/x-www-form-urlencoded")
    assert sent.status_code == 200 and sent.streaming
    b"".join(sent.streaming_content)
    assert ReportExportJob.objects.get(pk=job_id).download_tickets == {}
    for action in ("report.export_queued", "report.export_download_authorized", "report.downloaded"):
        assert AuditLog.objects.filter(action=action, target_id=str(job_id), actor=actor).count() == 1
    again = browser.post(url, form, content_type="application/x-www-form-urlencoded")
    assert again.status_code == 401


@pytest.mark.parametrize("surface", list(SURFACES))
def test_export_writes_are_refused_to_everyone_else(surface, monkeypatch):
    space, actor, args = _world(surface, monkeypatch)
    owner = _client(actor)
    queued = _queue(owner, surface, args)
    assert queued.status_code == 202, queued.data
    job_id = queued.data["id"]
    report_export_jobs.run_export_job(job_id)
    _, ticket_name, download_name = SURFACES[surface]
    ticket = reverse(ticket_name, args=[*args, job_id])
    download = reverse(download_name, args=[*args, job_id])

    other_space = live_space(f"d11-exp-{surface}-away", MODULE_KEYS)
    outsiders = [APIClient(), _client(member(space or other_space, f"d11-exp-{surface}-member")),
                 _client(make_staff(other_space, username=f"d11-exp-{surface}-foreign"))]
    if space is not None and surface == "platform":
        outsiders.append(_client(make_staff(space, username="d11-exp-local-manager")))
    before = AuditLog.objects.exclude(action="rls.capability_used").count()
    for client in outsiders:
        assert _queue(client, surface, args).status_code in {401, 403, 404}
        assert client.post(ticket).status_code in {401, 403, 404}
        form = urlencode({"ticket": "not-a-ticket"})
        assert client.post(download, form, content_type="application/x-www-form-urlencoded").status_code in {401, 403}
    assert AuditLog.objects.exclude(action="rls.capability_used").count() == before
    assert ReportExportJob.objects.count() == 1
    assert ReportExportJob.objects.get(pk=job_id).download_tickets == {}

    # Another person with the right to export gets the same answer for this job as for a missing one.
    peer = (make_staff(space, username="d11-exp-peer") if surface == "tenant"
            else superadmin(f"d11-exp-{surface}-peer"))
    client = _client(peer)
    foreign = client.post(ticket)
    missing = client.post(reverse(ticket_name, args=[*args, "00000000-0000-0000-0000-000000000000"]))
    assert foreign.status_code == 404
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data)

    if space is not None:
        space.enabled_modules.remove("reports")
        space.save(update_fields=["enabled_modules"])
        assert _queue(owner, surface, args).status_code == 404
        assert owner.post(ticket).status_code == 404


@pytest.mark.parametrize("surface", list(SURFACES))
def test_a_ticket_issued_before_the_right_ended_downloads_nothing(surface, monkeypatch):
    _space, actor, args = _world(surface, monkeypatch)
    client = _client(actor)
    queued = _queue(client, surface, args)
    assert queued.status_code == 202, queued.data
    job_id = queued.data["id"]
    report_export_jobs.run_export_job(job_id)
    _, ticket_name, download_name = SURFACES[surface]
    ticket = client.post(reverse(ticket_name, args=[*args, job_id]))
    assert ticket.status_code == 200, ticket.data
    browser = APIClient(**({"HTTP_ORIGIN": _origin()} if actor.is_superuser and _origin() else {}))

    type(actor).objects.filter(pk=actor.pk).update(is_active=False)
    refused = browser.post(reverse(download_name, args=[*args, job_id]), urlencode({"ticket": ticket.data["ticket"]}),
                           content_type="application/x-www-form-urlencoded")

    assert refused.status_code in {401, 403, 404}, refused.status_code
    assert not refused.streaming
    assert not AuditLog.objects.filter(action="report.downloaded", target_id=str(job_id)).exists()


def test_a_finished_file_is_not_served_once_the_personal_data_window_is_closed_or_replaced(monkeypatch):
    space, root, args = _world("platform", monkeypatch)
    opened = []
    real_open = views_report_export_jobs.open_report_stream
    monkeypatch.setattr(views_report_export_jobs, "open_report_stream",
                        lambda key: opened.append(key) or real_open(key))
    client = _client(root)
    queued = _queue(client, "platform", args)
    assert queued.status_code == 202, queued.data
    job_id = queued.data["id"]
    report_export_jobs.run_export_job(job_id)
    _, ticket_name, download_name = SURFACES["platform"]
    ticket_url = reverse(ticket_name, args=[*args, job_id])
    ticket = client.post(ticket_url)
    assert ticket.status_code == 200, ticket.data
    browser = APIClient(**({"HTTP_ORIGIN": _origin()} if _origin() else {}))

    def download():
        return browser.post(reverse(download_name, args=[*args, job_id]), urlencode({"ticket": ticket.data["ticket"]}),
                            content_type="application/x-www-form-urlencoded")

    pii_access.close_grant(root, PlatformPiiAccessGrant.objects.get(actor=root, closed_at__isnull=True))
    for refused in (client.post(ticket_url), download()):
        assert refused.status_code == 403 and not refused.streaming, refused.status_code

    pii_access.open_grant(root, space, "D11 export again")
    for refused in (client.post(ticket_url), download()):
        assert refused.status_code == 409 and not refused.streaming, refused.status_code
        assert refused.data["code"] == "report_export_scope_changed"

    assert opened == []  # the stored file is never even read
    assert not AuditLog.objects.filter(action="report.downloaded", target_id=str(job_id)).exists()
    assert len(ReportExportJob.objects.get(pk=job_id).download_tickets) == 1
