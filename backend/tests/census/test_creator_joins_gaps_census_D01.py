"""D01 creator-join gaps closed by real creator calls (CX9 C4): zero refuses, last slot admits, next refuses.

Each case drives the mounted creator route on its admitted transports. At a limit equal to the
current usage the request is refused with the exact typed 409
``<key>_quota_reached`` and writes no row and no audit; at usage + 1 it is admitted and writes exactly
one counted row; the next request is refused again with the same code and nothing new.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from tests.fork_parity.test_lim_h2_report_exports import storage as storage  # noqa: PLC0414
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.operations.route_support_cx11b_g4 import send
from tests.census.creator_observations_census_D01 import quota_attempt

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports, pytest.mark.area_membership, pytest.mark.area_platform]


@pytest.fixture(autouse=True)
def independent_limits(settings):
    settings.MANAGED_PLANS_ENABLED = False
    settings.PLATFORM_DOMAIN_SUFFIX = ""


def _limit(space, key, value):
    space.resource_limit_overrides = {**(space.resource_limit_overrides or {}), key: value}
    space.save(update_fields=["resource_limit_overrides"])


def _counted(space, action):
    return AuditLog.objects.filter(makerspace=space, action=action).count()


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route,method", [("container-detail", "PATCH"), ("container-move", "POST")])
def test_container_reactivation_counts_only_active_boxes(native, route, method):
    from apps.boxes.models import Box, QrCode

    space, client, _ = object_world(native)
    first = Box.objects.create(makerspace=space, label="First inactive", is_active=False)
    second = Box.objects.create(makerspace=space, label="Second inactive", is_active=False)
    active = Box.objects.filter(makerspace=space, is_active=True)
    used = active.count()
    rows = (Box.objects.all(), QrCode.objects.all(), AuditLog.objects.all())

    def enable(box):
        return send(client, method, reverse(route, args=[box.pk]), {"is_active": True})

    _limit(space, "boxes", used)
    refused = quota_attempt(lambda: enable(first), key="boxes", phase="refused", querysets=rows,
                            status=409, code="boxes_quota_reached")
    assert response_pair(refused) == (409, "boxes_quota_reached")
    _limit(space, "boxes", used + 1)

    def check_reactivation(response):
        first.refresh_from_db()
        assert (response.data["id"], response.data["is_active"], first.is_active) == (first.pk, True, True)
        assert response.data["code"] == str(first.code)
        assert active.count() == used + 1
        assert AuditLog.objects.filter(makerspace=space, action="container.moved", target_id=str(first.pk)).count() == 1

    quota_attempt(lambda: enable(first), key="boxes", phase="last_slot", querysets=rows,
                  status=200, check=check_reactivation)
    refused = quota_attempt(lambda: enable(second), key="boxes", phase="refused", querysets=rows,
                            status=409, code="boxes_quota_reached")
    assert response_pair(refused) == (409, "boxes_quota_reached")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_report_export_creator_zero_last_slot_and_next_are_exact(native):
    space, client, _ = object_world(native)
    url = reverse("report-export", kwargs={"makerspace_id": space.pk, "report_key": "active-loans"}) + "?format=csv"
    used = _counted(space, "report.downloaded")
    _limit(space, "report_exports_monthly", used)
    audits = AuditLog.objects.count()
    rows = (AuditLog.objects.all(),)
    call = lambda: send(client, "GET", url)
    refused = quota_attempt(call, key="report_exports_monthly", phase="refused", querysets=rows,
        status=409, code="report_exports_monthly_quota_reached")
    assert response_pair(refused) == (409, "report_exports_monthly_quota_reached")
    assert str(refused.data["limit"]) == str(used) and AuditLog.objects.count() == audits
    _limit(space, "report_exports_monthly", used + 1)
    def check_export(response):
        assert _counted(space, "report.downloaded") == used + 1
        assert response["Content-Type"].startswith("text/csv")
    admitted = quota_attempt(call, key="report_exports_monthly", phase="last_slot", querysets=rows,
        status=200, check=check_export)
    assert admitted.status_code == 200
    assert _counted(space, "report.downloaded") == used + 1
    audits = AuditLog.objects.count()
    again = quota_attempt(call, key="report_exports_monthly", phase="refused", querysets=rows,
        status=409, code="report_exports_monthly_quota_reached")
    assert response_pair(again) == (409, "report_exports_monthly_quota_reached")
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_prepared_report_download_consumes_exactly_one_quota_slot(method, storage):
    from apps.accounts.models import User
    from apps.operations.models_report_exports import ReportExportJob
    from tests.census.inventory_census_D07 import answer, clients_for
    from tests.census.test_report_export_roles_census_D07 import redeem
    from tests.fork_parity.test_lim_h2_report_exports import _render, _stream

    space, _, _ = object_world(False)
    actor = User.objects.get(username="sx-real-object-manager")
    browser = clients_for(actor, space)["browser"]
    args = [space.pk, "recently-added"]
    queued = browser.post(reverse("report-export-job", args=args))
    assert answer(queued) == (202, None)
    job = _render(queued.data["id"])
    download = reverse("report-export-job-download", args=[*args, job.pk])
    if method == "POST":
        ticket_path = reverse("report-export-job-ticket", args=[*args, job.pk])
        tickets = []
        for _ in range(2):
            issued = browser.post(ticket_path)
            assert answer(issued) == (200, None)
            tickets.append(issued.data["ticket"])
        first, second = tickets
        assert first != second

    def fetch(*, next_attempt=False):
        if method == "GET":
            return browser.get(download)
        return redeem(browser, download, second if next_attempt else first)

    key = "report_exports_monthly"
    code = "report_exports_monthly_quota_reached"
    used = _counted(space, "report.downloaded")
    rows = (ReportExportJob.objects.all(), AuditLog.objects.all())
    _limit(space, key, used)
    refusal = quota_attempt(fetch, key=key, phase="refused", querysets=rows, status=409, code=code)
    assert str(refusal.data["limit"]) == str(used)

    _limit(space, key, used + 1)

    def check_export(response):
        assert _stream(response, "text/csv") == storage[job.object_key]
        assert _counted(space, "report.downloaded") == used + 1
        assert AuditLog.objects.filter(makerspace=space, actor=actor,
                                       action="report.downloaded", target_id=str(job.pk)).count() == 1
        job.refresh_from_db()
        assert len(job.download_tickets) == (1 if method == "POST" else 0)

    quota_attempt(fetch, key=key, phase="last_slot", querysets=rows, status=200, check=check_export)
    refusal = quota_attempt(lambda: fetch(next_attempt=True), key=key, phase="refused", querysets=rows,
                            status=409, code=code)
    assert str(refusal.data["limit"]) == str(used + 1)


@pytest.mark.parametrize("preflight", ["queue", "ticket"])
def test_report_preflight_checks_capacity_without_consuming_a_download(preflight, storage):
    from apps.accounts.models import User
    from apps.operations.models_report_exports import ReportExportJob
    from apps.operations.report_download_ticket import ReportDownloadToken
    from tests.census.inventory_census_D07 import answer, clients_for
    from tests.fork_parity.test_lim_h2_report_exports import _render, _stream

    space, _, _ = object_world(False)
    actor = User.objects.get(username="sx-real-object-manager")
    browser = clients_for(actor, space)["browser"]
    args = [space.pk, "recently-added"]
    queue = reverse("report-export-job", args=args)
    assert answer(browser.get(queue)) == (200, None)
    jobs = ReportExportJob.objects.filter(makerspace=space, requested_by=actor)
    assert not jobs.exists()
    audit = AuditLog.objects.filter(makerspace=space, actor=actor)
    key = "report_exports_monthly"
    code = "report_exports_monthly_quota_reached"
    used = _counted(space, "report.downloaded")
    path = queue
    if preflight == "ticket":
        _limit(space, key, used + 1)
        queued = browser.post(queue)
        assert answer(queued) == (202, None), queued.data
        job = _render(queued.data["id"])
        path = reverse("report-export-job-ticket", args=[*args, job.pk])

    def call():
        return browser.post(path)

    def verify(result):
        assert _counted(space, "report.downloaded") == used
        retained = jobs.get()
        if preflight == "queue":
            assert (str(retained.pk), retained.status) == (result.data["id"], "queued")
            action = "report.export_queued"
        else:
            token = ReportDownloadToken(result.data["ticket"])
            assert retained.download_tickets == {token["jti"]: token["exp"]}
            action = "report.export_download_authorized"
        assert audit.get(action=action).target_id == str(retained.pk)

    rows = (ReportExportJob.objects.all(), AuditLog.objects.all())
    _limit(space, key, used)
    quota_attempt(call, key=key, phase="refused", querysets=rows, status=409, code=code)
    _limit(space, key, used + 1)
    quota_attempt(call, key=key, phase="last_slot", querysets=rows,
                  status=202 if preflight == "queue" else 200, check=verify)

    if preflight == "queue":
        job = _render(jobs.get().pk)
    download = reverse("report-export-job-download", args=[*args, job.pk])
    admitted = browser.get(download)
    assert answer(admitted) == (200, None)
    assert _stream(admitted, "text/csv") == storage[job.object_key]
    assert _counted(space, "report.downloaded") == used + 1
    quota_attempt(call, key=key, phase="refused", querysets=rows, status=409, code=code)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_member_card_manual_issue_creator_zero_last_slot_and_next_are_exact(native):
    from apps.makerspaces.models import MemberCard
    from tests.accounts.account_factories import make_membership
    from tests.return_helpers import make_user
    space, client, _ = object_world(native)
    first = make_membership(make_user("recon-card-first"), space)
    second = make_membership(make_user("recon-card-second"), space)
    from apps.managed_hosting.extra_quotas import extra_used
    used = extra_used(space, "member_cards_issued_monthly")
    _limit(space, "member_cards_issued_monthly", used)
    cards, audits = MemberCard.objects.count(), AuditLog.objects.count()
    issue = lambda membership: send(client, "POST", reverse("admin-member-card-issue", kwargs={  # noqa: E731
        "makerspace_id": space.pk, "membership_id": membership.pk}), {})
    rows = (MemberCard.objects.all(), AuditLog.objects.all())
    refused = quota_attempt(lambda: issue(first), key="member_cards_issued_monthly", phase="refused",
        querysets=rows, status=409, code="member_cards_issued_monthly_quota_reached")
    assert response_pair(refused) == (409, "member_cards_issued_monthly_quota_reached")
    assert (MemberCard.objects.count(), AuditLog.objects.count()) == (cards, audits)
    _limit(space, "member_cards_issued_monthly", used + 1)
    def check_card(response):
        assert MemberCard.objects.filter(membership=first).count() == 1
        assert MemberCard.objects.count() == cards + 1
    admitted = quota_attempt(lambda: issue(first), key="member_cards_issued_monthly", phase="last_slot",
        querysets=rows, status=201, check=check_card)
    assert admitted.status_code == 201 and MemberCard.objects.filter(membership=first).count() == 1
    cards, audits = MemberCard.objects.count(), AuditLog.objects.count()
    again = quota_attempt(lambda: issue(second), key="member_cards_issued_monthly", phase="refused",
        querysets=rows, status=409, code="member_cards_issued_monthly_quota_reached")
    assert response_pair(again) == (409, "member_cards_issued_monthly_quota_reached")
    assert (MemberCard.objects.count(), AuditLog.objects.count()) == (cards, audits)


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_analytics_connection_creator_zero_last_slot_and_next_are_exact(surface, settings, monkeypatch):
    from apps.analytics.models import AnalyticsConnection
    from tests.inventory.test_creator_limit_concurrency_cx7 import callers
    from tests.return_helpers import make_space
    space = make_space(f"recon-analytics-{surface}")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"analytics"})
    space.save(update_fields=["enabled_modules"])
    client = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("admin-makerspace-analytics-connection", args=[space.pk])
    _limit(space, "analytics_connections", 0)
    before = (list(AnalyticsConnection.objects.filter(makerspace=space).values()), AuditLog.objects.count())
    rows = (AnalyticsConnection.objects.all(), AuditLog.objects.all())
    call = lambda: client.patch(url, {"metabase_url": "https://analytics.example.test"}, format="json")
    refused = quota_attempt(call, key="analytics_connections", phase="refused", querysets=rows,
        status=409, code="analytics_connections_quota_reached")
    assert response_pair(refused) == (409, "analytics_connections_quota_reached")
    assert (list(AnalyticsConnection.objects.filter(makerspace=space).values()), AuditLog.objects.count()) == before
    _limit(space, "analytics_connections", 1)
    def check_connection(response):
        assert AnalyticsConnection.objects.get(makerspace=space).metabase_url == "https://analytics.example.test"
    admitted = quota_attempt(call, key="analytics_connections", phase="last_slot", querysets=rows,
        status=200, check=check_connection)
    assert admitted.status_code == 200, admitted.data
    assert AnalyticsConnection.objects.get(makerspace=space).metabase_url == "https://analytics.example.test"
