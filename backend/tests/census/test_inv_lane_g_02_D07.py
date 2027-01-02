"""Lane G: report export jobs on the space, platform and deployment surfaces (claims in inv_lane_g_02_D07).

Another owner's real job answers exactly like a missing one, and so does the home job under another report's name. A report
name is a catalog word rather than a tenant object, so where no job is named an unknown one is refused (decision 1081(3)).
"""
from urllib.parse import urlencode
from uuid import UUID

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models_pii_access import PlatformPiiAccessGrant
from apps.audit.models import AuditLog
from apps.operations import report_export_jobs
from apps.operations.models_report_exports import ReportExportJob
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.operations.test_report_export_writes_d11 import SURFACES, _client, _origin, _queue, _world
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenancy, pytest.mark.inv_operations]

NOBODY = UUID(int=987654321)
FORM = "application/x-www-form-urlencoded"
DETAIL = {"tenant": "report-export-job-detail", "platform": "platform-tenant-report-job-detail",
          "aggregate": "report-export-job-detail-aggregate"}
ESTIMATE = {"tenant": "report-export-estimate", "platform": "platform-tenant-report-estimate",
            "aggregate": "report-export-estimate-aggregate"}


def _away_client(surface, args):
    """(client, URL args) of another owner of a real job: another space, or another superadmin for deployment reports."""
    if surface == "aggregate":
        return _client(superadmin("d07-g2-away")), args
    space = live_space(f"d07-g2-{surface}-away", MODULE_KEYS)
    if surface == "tenant":
        return _client(make_staff(space, username="d07-g2-away-staff")), [space.pk, args[1]]
    root = superadmin("d07-g2-platform-away")
    PlatformPiiAccessGrant.objects.create(actor=root, makerspace=space, reason="D07 export", opened_at=timezone.now(),
                                          expires_at=timezone.now() + timezone.timedelta(hours=1))
    return _client(root), [space.pk, args[1]]


def _ready(client, surface, args):
    cache.clear()
    queued = _queue(client, surface, args)
    assert queued.status_code == 202, queued.data
    report_export_jobs.run_export_job(queued.data["id"])
    return queued.data["id"]


def _state():
    return (list(ReportExportJob.objects.order_by("pk").values()),
            AuditLog.objects.exclude(action="rls.capability_used").count())


def _same_refusal(send, first, second, status):
    before = _state()
    answers = [send(first), send(second)]
    assert [answer.status_code for answer in answers] == [status, status], [getattr(a, "data", None) for a in answers]
    assert answers[0].data == answers[1].data
    assert _state() == before


@pytest.mark.parametrize("surface", list(SURFACES))
def test_another_owners_job_and_another_report_name_answer_like_a_missing_one(surface, monkeypatch):
    _space, actor, args = _world(surface, monkeypatch)
    client = _client(actor)
    other, away_args = _away_client(surface, args)
    own = _ready(client, surface, args)
    foreign = _ready(other, surface, away_args)
    prefix, key = args[:-1], args[-1]
    _, ticket_name, download_name = SURFACES[surface]

    ticket = client.post(reverse(ticket_name, args=[*args, own]))
    assert ticket.status_code == 200, ticket.data
    browser = APIClient(**({"HTTP_ORIGIN": _origin()} if actor.is_superuser and _origin() else {}))
    form = urlencode({"ticket": ticket.data["ticket"]})
    calls = (
        (404, DETAIL[surface], client.get),
        (404, ticket_name, client.post),
        (404, download_name, client.get),
        (401, download_name, lambda url: browser.post(url, form, content_type=FORM)),
    )
    for status, name, send in calls:
        url = lambda report, job: reverse(name, args=[*prefix, report, job])  # noqa: E731
        _same_refusal(send, url(key, foreign), url(key, NOBODY), status)
        _same_refusal(send, url("most-lent", own), url("d07-missing", own), status)

    detail = client.get(reverse(DETAIL[surface], args=[*args, own]))
    assert detail.status_code == 200 and detail.data["status"] == "ready", detail.data
    for send in (client.get, lambda url: browser.post(url, form, content_type=FORM)):
        sent = send(reverse(download_name, args=[*args, own]))
        assert sent.status_code == 200 and sent.streaming
        b"".join(sent.streaming_content)


@pytest.mark.parametrize("surface", list(SURFACES))
def test_an_unknown_report_name_is_refused_where_no_job_is_named(surface, monkeypatch):
    _space, actor, args = _world(surface, monkeypatch)
    client = _client(actor)
    unknown = [*args[:-1], "d07-missing"]
    routes = ((client.get, SURFACES[surface][0], 200), (client.post, SURFACES[surface][0], 202),
              (client.get, ESTIMATE[surface], 200))
    for send, name, success in routes:
        cache.clear()
        before = _state()
        refused = send(reverse(name, args=unknown) + "?format=csv")
        assert 400 <= refused.status_code < 500 and refused.data["code"], refused.data
        assert _state() == before
        home = send(reverse(name, args=args) + "?format=csv")
        assert home.status_code == success, home.data
