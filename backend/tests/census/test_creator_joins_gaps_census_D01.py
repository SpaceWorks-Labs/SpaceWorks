"""D01 creator-join gaps closed by real creator calls (CX9 C4): zero refuses, last slot admits, next refuses.

HTTP cases exercise the exact typed quota refusal and unchanged domain rows. Delivery cases
assert their durable refusal rows and verify the provider remained untouched.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from tests.fork_parity.test_lim_h2_report_exports import storage as storage  # noqa: PLC0414
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.notifications.test_support_m1b import push_case as push_case  # noqa: PLC0414
from tests.operations.route_support_cx11b_g4 import send
from tests.census.creator_observations_census_D01 import quota_attempt

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports, pytest.mark.area_membership, pytest.mark.area_platform]


@pytest.fixture(autouse=True)
def independent_limits(settings):
    settings.MANAGED_PLANS_ENABLED = False
    settings.PLATFORM_DOMAIN_SUFFIX = ""


def _confirm_identity(username):
    """Record the step-up proof for the account's device session, as POST /auth/reauth does."""
    from django.utils import timezone

    from apps.accounts.models import User
    from apps.accounts.models_devices import DeviceRefreshFamily
    from apps.accounts.models_reauthentication import ReauthenticationSession
    from apps.accounts.reauthentication import versions

    user = User.objects.get(username=username)
    family = DeviceRefreshFamily.objects.get(grant__user=user)
    ReauthenticationSession.objects.create(session_id=f"device:{family.pk}", user=user, surface="member",
                                           auth_time=timezone.now(), **versions(user))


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
        # "moved" is only for a changed parent since app commit c04766918.
        assert AuditLog.objects.filter(makerspace=space, action="container.updated", target_id=str(first.pk)).count() == 1

    quota_attempt(lambda: enable(first), key="boxes", phase="last_slot", querysets=rows,
                  status=200, check=check_reactivation)
    refused = quota_attempt(lambda: enable(second), key="boxes", phase="refused", querysets=rows,
                            status=409, code="boxes_quota_reached")
    assert response_pair(refused) == (409, "boxes_quota_reached")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ["containers", "qr-boxes", "qr-containers"])
def test_container_creators_spend_the_same_last_active_box_slot(native, route):
    from apps.boxes.models import Box, QrCode

    space, client, _ = object_world(native)
    active = Box.objects.filter(makerspace=space, is_active=True)
    used = active.count()
    rows = (Box.objects.all(), QrCode.objects.all(), AuditLog.objects.all())
    kwargs = {"makerspace_id": space.pk} if route == "containers" else None
    url = reverse(route, kwargs=kwargs)
    action = "container.created" if route == "containers" else "qr.box_created"
    key, code = "boxes", "boxes_quota_reached"

    def create(label):
        body = {"label": label}
        if kwargs is None:
            body["makerspace_id"] = space.pk
        return client.post(url, body, format="json")

    _limit(space, key, used)
    quota_attempt(lambda: create("Last box"), key=key, phase="refused", querysets=rows, status=409, code=code)
    _limit(space, key, used + 1)

    def verify_created(response):
        box = active.get(label="Last box")
        qr = QrCode.objects.get(makerspace=space, target_type=QrCode.TargetType.BOX, target_id=box.pk)
        assert (response.data["id"], response.data["code"], qr.payload) == (box.pk, str(box.code), str(box.code))
        assert active.count() == used + 1
        assert AuditLog.objects.filter(makerspace=space, action=action, target_id=str(box.pk)).count() == 1

    quota_attempt(lambda: create("Last box"), key=key, phase="last_slot", querysets=rows,
                  status=201, check=verify_created)
    quota_attempt(lambda: create("Extra box"), key=key, phase="refused", querysets=rows, status=409, code=code)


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
@pytest.mark.parametrize("provider", ["metabase", "grafana"])
def test_analytics_connection_creator_zero_last_slot_and_next_are_exact(surface, provider, settings, monkeypatch):
    from apps.analytics.models import AnalyticsConnection
    from apps.managed_hosting.extra_quotas import extra_used
    from tests.inventory.test_creator_limit_concurrency_cx7 import callers
    from tests.return_helpers import make_space
    space = make_space(f"recon-analytics-{surface}")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"analytics"})
    space.save(update_fields=["enabled_modules"])
    client = callers(space, surface, settings, monkeypatch)[0]
    # Connection writes need a step-up (app commit 52b24946b). The browser client carries its proof already
    # (force_recent_authenticate); a native device session has to record one.
    if surface != "browser":
        _confirm_identity(f"{space.slug}-{surface}")
    rows = (AnalyticsConnection.objects.all(), AuditLog.objects.all())
    key, code = "analytics_connections", "analytics_connections_quota_reached"
    routings = {"metabase": "admin-makerspace-analytics-connection", "grafana": "admin-makerspace-grafana-connection"}
    address = "https://analytics.example.test"
    other = next(name for name in routings if name != provider)

    def connect(name):
        url = reverse(routings[name], args=[space.pk])
        return client.patch(url, {f"{name}_url": address}, format="json")

    _limit(space, key, 0)
    assert extra_used(space, key) == 0
    quota_attempt(lambda: connect(provider), key=key, phase="refused", querysets=rows, status=409, code=code)
    _limit(space, key, 1)

    def check_connection(response):
        saved = AnalyticsConnection.objects.get(makerspace=space)
        assert response.data[f"{provider}_url"] == getattr(saved, f"{provider}_url") == address
        assert getattr(saved, f"{other}_url") == "" and extra_used(space, key) == 1

    quota_attempt(lambda: connect(provider), key=key, phase="last_slot", querysets=rows,
                  status=200, check=check_connection)
    quota_attempt(lambda: connect(other), key=key, phase="refused", querysets=rows, status=409, code=code)


@pytest.mark.parametrize("surface", ["browser", "native", "station"])
def test_badge_print_start_checks_one_slot_before_returning_the_badge(surface, settings):
    from uuid import uuid4

    from apps.card_designs.models import CardJob
    from apps.events.models import EventBadgePrint, EventIdCard
    from tests.census.inventory_census_D07 import clients_for
    from tests.events.test_event_checkin_station import ORIGIN, STATION_HEADERS, rotate_station, start_station
    from tests.parity_0120.e_b2.test_roster_station import _roster_world

    if surface == "station":
        from cryptography.fernet import Fernet
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
        settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
        settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    space, event, manager, registration = _roster_world(f"d01-badge-{surface}")
    card = EventIdCard.objects.get(event=event, registration=registration, status=EventIdCard.Status.ACTIVE)
    if surface == "station":
        credentials = rotate_station(event, manager)
        client, started = start_station(credentials)
        assert response_pair(started) == (204, None)
        token = credentials["public_token"]
        desk = reverse("event-check-in-station-badge", args=[token, registration.pk])
        receipts = reverse("event-check-in-station-badge-receipts", args=[token])
        headers, method = STATION_HEADERS, "station"
    else:
        client = clients_for(manager, space)[surface]
        desk = reverse("admin-event-badge-desk", args=[event.pk]) + f"?registration_id={registration.pk}"
        receipts = reverse("admin-event-badge-print-receipts", args=[event.pk])
        headers, method = {}, "desk"

    key = "event_badge_prints_monthly"
    code = "event_badge_prints_monthly_quota_reached"
    rows = (CardJob.objects.all(), EventBadgePrint.objects.all(), AuditLog.objects.all())
    printed = EventBadgePrint.objects.filter(event=event)
    _limit(space, key, 0)
    quota_attempt(lambda: client.get(desk, **headers), key=key, phase="refused",
                  querysets=rows, status=409, code=code)

    _limit(space, key, 1)

    def verify_print_start(response):
        assert (response.data["event"]["id"], response.data["badge"]["registration_id"]) == (
            event.pk, registration.pk,
        )
        assert response.data["badge"]["card_id"] == card.pk
        assert response["Cache-Control"] == "private, no-store"
        assert not printed.exists()

    quota_attempt(lambda: client.get(desk, **headers), key=key, phase="last_slot",
                  querysets=rows, status=200, check=verify_print_start)
    operation_id = uuid4()
    recorded = client.post(receipts, {"receipts": [{"operation_id": str(operation_id),
        "registration_id": registration.pk}]}, format="json", **headers)
    assert response_pair(recorded) == (200, None) and recorded.data == {"recorded": 1, "duplicates": 0}
    receipt = printed.get()
    assert (receipt.operation_id, receipt.registration_id, receipt.method) == (operation_id, registration.pk, method)
    assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed", target_id=str(event.pk)).count() == 1
    quota_attempt(lambda: client.get(desk, **headers), key=key, phase="refused",
                  querysets=rows, status=409, code=code)


@pytest.mark.parametrize("surface", ["browser", "native"])
def test_event_bulk_card_job_reserves_the_last_print_slot(surface, monkeypatch):
    from apps.card_designs.models import CardJob
    from apps.events.models import EventBadgePrint, EventIdCard
    from tests.census.inventory_census_D07 import clients_for
    from tests.parity_0120.e_b2.test_roster_station import _roster_world

    space, event, manager, registration = _roster_world(f"d01-badge-job-{surface}")
    card = EventIdCard.objects.get(event=event, registration=registration, status=EventIdCard.Status.ACTIVE)
    client = clients_for(manager, space)[surface]
    url = reverse("admin-event-card-jobs", args=[event.pk])
    sent_to_worker = []
    monkeypatch.setattr("apps.card_designs.tasks.dispatch", sent_to_worker.append)
    jobs = CardJob.objects.filter(makerspace=space, scope="event", scope_id=event.pk)
    rows = (CardJob.objects.all(), EventBadgePrint.objects.all(), AuditLog.objects.all())
    key = "event_badge_prints_monthly"
    code = "event_badge_prints_monthly_quota_reached"

    def queue(kind):
        return client.post(url, {"kind": kind}, format="json")

    _limit(space, key, 0)
    quota_attempt(lambda: queue("bulk_per_person"), key=key, phase="refused",
                  querysets=rows, status=409, code=code)
    _limit(space, key, 1)

    def verify_reservation(response):
        job = jobs.get()
        assert (str(job.pk), job.state, job.total, job.targets) == (
            str(response.data["id"]), CardJob.State.QUEUED, 1, [card.pk],
        )
        assert job.params["receipts_on_success"] is True
        assert not EventBadgePrint.objects.filter(event=event).exists()
        assert AuditLog.objects.filter(makerspace=space, action="card_job.queued", target_id=str(job.pk)).count() == 1

    quota_attempt(lambda: queue("bulk_per_person"), key=key, phase="last_slot",
                  querysets=rows, status=201, check=verify_reservation)
    quota_attempt(lambda: queue("zip"), key=key, phase="refused", querysets=rows, status=409, code=code)
    assert sent_to_worker == [jobs.get().pk]


@pytest.mark.parametrize("channel", ["telegram", "slack", "mattermost", "discord", "webhook"])
def test_room_dispatch_records_refusals_and_only_the_last_quota_slot_sends(channel, monkeypatch):
    from apps.integrations.models import DailyNotificationCounter, NotificationDeliveryLog
    from tests.makerspaces.test_messaging_fanout_limits_cx7_p4b import fanout, setup

    space, provider_calls = setup(channel, monkeypatch)
    counters = DailyNotificationCounter.objects.filter(makerspace=space, channel=channel)
    logs = NotificationDeliveryLog.objects.filter(makerspace=space, channel=channel)
    denied = ("failed", "notification_quota_exceeded")

    def execute(expected, used):
        previous = set(logs.values_list("pk", flat=True))
        rows = fanout(space, channel)
        actual = {row.pk: (row.status, row.error) for row in rows}
        assert sorted(actual.values()) == expected
        assert dict((pk, (status, error)) for pk, status, error in logs.exclude(pk__in=previous)
                    .values_list("pk", "status", "error")) == actual
        for row in rows:
            assert (row.quota_reserved_at is not None, row.attempts) == ((True, 1) if row.status == "sent" else (False, 0))
        assert counters.get().count == len(provider_calls) == used

    _limit(space, channel, 0)
    execute([denied, denied], 0)
    _limit(space, channel, 1)
    execute([denied, ("sent", "")], 1)
    execute([denied, denied], 1)
    assert list(AuditLog.objects.filter(makerspace=space, action="operations.quota_warning",
        meta__quota_key=f"daily.{channel}").order_by("pk").values_list("meta__threshold", flat=True)) == [100, 80]


@pytest.mark.parametrize("push_case", ["fcm", "apns"], indirect=True)
def test_native_push_worker_checks_platform_capacity_for_each_addressed_device(push_case, monkeypatch):
    from apps.integrations.dispatch_channels import dispatch_channel
    from apps.integrations.models_tracking import PushDeliveryAttempt
    from apps.integrations.tasks import deliver_notification_task
    from apps.managed_hosting.platform_limits import platform_used
    from tests.integrations.test_push_payload_m1b import add_local_staff

    space = push_case.space
    recipient = add_local_staff(push_case)
    key = "platform_push_monthly"
    queued = []
    monkeypatch.setattr(deliver_notification_task, "delay", queued.append)

    # Queue first. A cap imposed between queueing and delivery must be checked by the worker.
    for text in ("Initially refused", "Last device send", "One device too many"):
        [log] = dispatch_channel(makerspace=space, channel="native_push", feature="bookings",
                                 event="confirmed", text_body=text)
        assert (log.status, log.error) == ("pending", "")
    assert len(queued) == 3

    def execute(log_id, status, error, used):
        deliver_notification_task.run(log_id)
        attempt = PushDeliveryAttempt.objects.get(delivery_log_id=log_id)
        assert (attempt.recipient_id, attempt.provider_source, attempt.status, attempt.last_error) == (
            recipient.pk, "platform", status, error,
        )
        assert platform_used(space, key) == len(push_case.calls) == used

    _limit(space, key, 0)
    execute(queued[0], "skipped", "platform_credential_limit_reached", 0)
    _limit(space, key, 1)
    execute(queued[1], "sent", "", 1)
    execute(queued[2], "skipped", "platform_credential_limit_reached", 1)
    execute(queued[2], "skipped", "platform_credential_limit_reached", 1)
    assert AuditLog.objects.filter(makerspace=space, action="platform_credential_limit.reached", meta__key=key).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("mode", ["create", "reactivate"])
def test_active_webhook_creators_spend_the_same_quota(native, mode, monkeypatch):
    import socket

    from apps.integrations.models_destinations import NotificationDestination
    from apps.managed_hosting.extra_quotas import extra_used
    from tests.census.adapters.d07_factory import public_dns

    original_dns = socket.getaddrinfo

    def resolve(host, port, *args, **kwargs):
        if (host, port) == ("d01-webhook.example.test", 443):
            return public_dns(host, port, *args, **kwargs)
        return original_dns(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    space, client, _ = object_world(native)
    rooms = NotificationDestination.objects.filter(makerspace=space, channel="webhook")
    keys = ("Last webhook", "Extra webhook")
    rows = (NotificationDestination.objects.all(), AuditLog.objects.all())
    key, code = "webhook_endpoints", "webhook_endpoints_quota_reached"
    active_before = extra_used(space, key)
    listing = reverse("admin-notification-destinations", args=[space.pk])

    def create(label, *, active=True):
        return client.post(listing, {"channel": "webhook", "label": label, "is_active": active,
                                     "webhook_url": "https://d01-webhook.example.test/hooks"}, format="json")

    if mode == "reactivate":
        for label in keys:
            assert response_pair(create(label, active=False)) == (201, None)

    def admit(label):
        if mode == "create":
            return create(label)
        detail = reverse("admin-notification-destination-detail", args=[space.pk, rooms.get(label=label).pk])
        return client.put(detail, {"label": label, "is_active": True}, format="json")

    def verify(response):
        row = rooms.get(label=keys[0])
        assert (response.data["id"], response.data["is_active"], row.is_active) == (row.pk, True, True)
        assert extra_used(space, key) == active_before + (1 if mode == "create" else 2)
        action = "notification.destination_created" if mode == "create" else "notification.destination_updated"
        audit = AuditLog.objects.filter(makerspace=space, action=action).latest("pk")
        if mode == "create":
            assert audit.meta["label"] == keys[0]
        else:
            assert (audit.meta["destination_id"], audit.meta["is_active_before"], audit.meta["is_active_after"]) == (
                row.pk, False, True,
            )

    if mode == "reactivate":
        # A switched-off destination is already counted, so switching it on spends nothing more.
        _limit(space, key, active_before + 2)
        quota_attempt(lambda: admit(keys[0]), key=key, phase="admitted", querysets=rows, status=200, check=verify)
        quota_attempt(lambda: create("Third webhook"), key=key, phase="refused", querysets=rows,
                      status=409, code=code)
        return
    _limit(space, key, active_before)
    quota_attempt(lambda: admit(keys[0]), key=key, phase="refused", querysets=rows, status=409, code=code)
    _limit(space, key, active_before + 1)
    quota_attempt(lambda: admit(keys[0]), key=key, phase="last_slot", querysets=rows,
                  status=201 if mode == "create" else 200, check=verify)
    quota_attempt(lambda: admit(keys[1]), key=key, phase="refused", querysets=rows, status=409, code=code)


def test_card_template_import_spends_one_slot_before_writing_the_document():
    from apps.card_designs import resolution, templates, templates_files
    from apps.card_designs.models import CardDesignAsset, CardTemplate
    from apps.managed_hosting.extra_quotas import extra_used
    from tests.census.inventory_census_D07 import clients_for
    from tests.l3_local.helpers import card_space, manager

    source = card_space("d01-template-source")
    author = manager(source)
    design, _ = resolution.get_or_create(source, "member_cards", actor=author)
    saved = templates.create_from_design(author, source, design, "Source template")
    exported = templates_files.export_file(source, saved)
    target = card_space("d01-template-target")
    importer = manager(target)
    client = clients_for(importer, target)["browser"]
    path = reverse("admin-card-template-import", args=[target.pk])
    rows = (CardTemplate.objects.all(), CardDesignAsset.objects.all(), AuditLog.objects.all())
    key, code = "card_templates", "card_templates_quota_reached"

    def import_template(name):
        return client.post(path, {"file": {**exported, "name": name}}, format="json")

    def verify(response):
        row = CardTemplate.objects.get(makerspace=target)
        assert (str(response.data["id"]), response.data["name"], row.name) == (str(row.pk), "Last template", "Last template")
        assert response.data["document"] == row.document
        assert extra_used(target, key) == 1
        assert AuditLog.objects.filter(makerspace=target, actor=importer, action="card_template.imported",
                                       target_id=str(row.pk)).count() == 1

    _limit(target, key, 0)
    quota_attempt(lambda: import_template("Last template"), key=key, phase="refused",
                  querysets=rows, status=409, code=code)
    _limit(target, key, 1)
    quota_attempt(lambda: import_template("Last template"), key=key, phase="last_slot",
                  querysets=rows, status=201, check=verify)
    quota_attempt(lambda: import_template("Extra template"), key=key, phase="refused",
                  querysets=rows, status=409, code=code)


def test_telegram_diagnostic_spends_the_last_room_send_slot(monkeypatch):
    from apps.integrations.models import DailyNotificationCounter

    space, client, _ = object_world(False)
    space.telegram_group_chat_id = "-100200301"
    space.set_telegram_bot_token("test-only-token")
    space.save()
    provider_calls = []

    def send_message(target, message):
        provider_calls.append((target.pk, message))
        return True

    monkeypatch.setattr("apps.integrations.views.send_message", send_message)
    key, code = "telegram", "notification_quota_exceeded"
    rows = (DailyNotificationCounter.objects.all(), AuditLog.objects.all())
    counters = DailyNotificationCounter.objects.filter(makerspace=space, channel=key)

    def diagnostic():
        return client.post(reverse("telegram-test-alert"), {"makerspace_id": space.pk,
                           "message": "Check room quota"}, format="json")

    _limit(space, key, 0)
    # The first refusal intentionally creates the zero-usage counter and the
    # once-per-threshold warning. A repeat at the same cap must write nothing.
    assert response_pair(diagnostic()) == (400, code)
    assert counters.get().count == 0 and provider_calls == []
    warnings = AuditLog.objects.filter(makerspace=space, action="operations.quota_warning", meta__quota_key="daily.telegram")
    assert list(warnings.values_list("meta__threshold", flat=True)) == [100]
    quota_attempt(diagnostic, key=key, phase="refused", querysets=rows, status=400, code=code)
    _limit(space, key, 1)

    def verify(response):
        assert response.data["delivered"] is True
        assert counters.get().count == 1 and provider_calls == [(space.pk, "Check room quota")]
        assert AuditLog.objects.filter(makerspace=space, action="telegram.test_sent").count() == 1

    quota_attempt(diagnostic, key=key, phase="last_slot", querysets=rows, status=200, check=verify)
    quota_attempt(diagnostic, key=key, phase="refused", querysets=rows, status=400, code=code)
    assert provider_calls == [(space.pk, "Check room quota")]
