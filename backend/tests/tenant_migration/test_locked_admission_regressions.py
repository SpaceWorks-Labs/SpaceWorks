"""Exact response and activity regressions for the source-gate admission probe."""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import RequestFactory
from django.urls import path, reverse
from django.utils import timezone
from oauth2_provider.models import get_access_token_model
from psycopg2 import OperationalError
from rest_framework.request import Request

from apps.accounts import channel_usage
from apps.accounts.models import DeviceGrant, User
from apps.accounts.models_activity import DeviceActivityDay, WebSessionActivityDay
from apps.accounts.models_mfa_grace import StaffMfaGrace
from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.accounts.services_tokens import revoke_device_grant
from apps.apiclients import telemetry
from apps.apiclients.models import ApiClient
from apps.apiclients.models_tokens import PersonalAccessToken, digest
from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.audit.models import AuditLog
from apps.boxes.models import QrCode, QrScanEvent
from apps.devices.models import Device
from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import Makerspace, VolunteerHourEntry
from apps.payments import unbooked_refused
from apps.tenant_migration import gate_locks, gate_runtime, locked_request
from apps.tenant_migration import middleware as gate_middleware
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.accounts.account_factories import device_grant, make_membership
from tests.api_r2.test_person_credentials import _bearer
from tests.census.switches_census_D13 import world
from tests.census.test_connections_census_D13_write_routes import route as write_route
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_member, make_product, make_space, make_user
from tests.stage4.helpers import bearer_client
from tests.test_apiclient_usage_telemetry import FakeRedis
from tests.test_problem_report_triage import _returned_report
from tests.tenant_migration.test_concealment_person_tokens import (
    LOCKS, _assert_same_refusal, _member_post, _token,
)
from tests.tenant_migration.test_concealment_person_tokens import delegated_routes  # noqa: F401 - pytest fixture


pytestmark = pytest.mark.django_db(transaction=True)
PAUSED = {"detail": "This space is paused by the platform operator.", "code": "space_suspended"}
READ_ONLY = {
    "detail": "This space is read-only: you can view and export, but nothing new can be created.",
    "code": "space_read_only",
}
FROZEN = {
    "detail": "This makerspace is temporarily frozen for tenant migration.",
    "code": "tenant_migration_quiesced", "purpose": "migration",
}
NOT_FOUND = {"detail": "Not found.", "code": "not_found"}
OTHER_SPACE = {"detail": "Makerspace target does not match the selected makerspace.", "code": "permission_denied"}


def _assert_post_response(response, status, body, *, allow="POST, OPTIONS"):
    assert (response.status_code, response.json()["code"]) == (status, body["code"]), response.content
    assert response.json() == body
    assert response["Content-Type"] == "application/json"
    assert response["Allow"] == allow
    assert "Retry-After" not in response
    assert "WWW-Authenticate" not in response


def _qr_post(client, space_id, product_id):
    return client.post("/api/v1/admin/qr/tools", {"makerspace_id": space_id, "product_id": product_id}, format="json")


def _hide_target_from_the_first_check(monkeypatch):
    """Let only the sign-in find the target: the later gate stands behind the check before dispatch."""
    resolve = gate_middleware._http_route_targets

    def after_parsing(request, match):
        return resolve(request, match) if isinstance(request, Request) else (set(), True)

    monkeypatch.setattr(gate_middleware, "_http_route_targets", after_parsing)
    monkeypatch.setattr(gate_middleware, "tenant_target_absent", lambda *args: False)


@pytest.mark.parametrize("space_id,taken", [
    (0, [gate_locks.UNSCOPED_WRITER_LOCK_KEY]), (-1, [gate_locks.UNSCOPED_WRITER_LOCK_KEY]),
    (2**31, []),  # A well-formed number of no space is refused before dispatch, so nothing needs a lock.
], ids=["zero", "negative", "int32-overflow"])
def test_qr_tool_out_of_range_makerspace_keeps_superadmin_missing_space_response(space_id, taken, monkeypatch):
    root = make_user("locked-qr-range-root", role=User.Role.SUPERADMIN)
    client = bearer_client(root)
    acquire = gate_locks._BoundarySharedLock.acquire
    keys = []

    def record_key(lock):
        keys.append(lock.makerspace_id)
        return acquire(lock)

    missing = _qr_post(client, MISSING, MISSING)
    monkeypatch.setattr(gate_locks._BoundarySharedLock, "acquire", record_key)
    out_of_range = _qr_post(client, space_id, MISSING)

    _assert_post_response(missing, 404, NOT_FOUND)
    _assert_same_refusal(out_of_range, missing, 404, "not_found")
    assert keys == taken


def test_existing_makerspace_above_int32_refuses_path_and_body_writes():
    space = Makerspace.objects.create(pk=2**31, name="Large ID", slug="locked-large-id")
    client = bearer_client(make_user("locked-large-id-root", role=User.Role.SUPERADMIN))
    path = client.post(reverse("admin-inventory", args=[space.pk]), {"name": "Item"}, format="json")
    body = _qr_post(client, space.pk, MISSING)

    for response in (path, body):
        assert (response.status_code, response.json()["code"]) == (503, "tenant_migration_gate_unavailable")
        assert response.json() == {
            "detail": "The source migration write gate is unavailable.", "code": "tenant_migration_gate_unavailable",
        }


def test_missing_makerspace_above_int32_keeps_ordinary_path_refusal():
    client = bearer_client(make_user("locked-missing-large-id-root", role=User.Role.SUPERADMIN))

    def create(space_id):
        return client.post(reverse("admin-inventory", args=[space_id]), {"name": "Item"}, format="json")

    ordinary, missing = create(MISSING), create(2**31)
    _assert_post_response(ordinary, 404, NOT_FOUND, allow="GET, POST, HEAD, OPTIONS")
    _assert_same_refusal(missing, ordinary, 404, "not_found")


@pytest.mark.parametrize("late", [False, True], ids=["before-dispatch", "at-sign-in"])
@pytest.mark.parametrize("kind", ["jwt", "pat", "oauth"])
def test_late_tenant_lock_acquisition_failure_returns_typed_503(kind, late, monkeypatch):
    space = world("late-qr-lock-unavailable", {"qr_management"})
    actor = make_member("late-qr-lock-manager", space)
    session = bearer_client(actor, recent=True)
    client = session if kind == "jwt" else _bearer(_token(kind, actor, space, ["staff:write"], session=session))
    item = make_product(space)
    connect = gate_locks._new_lock_connection
    attempts = []

    def fail_tenant_lock_connection():
        attempts.append(True)
        if late and len(attempts) == 1:
            return connect()  # The unresolved HTTP request still acquires the global writer key.
        raise OperationalError("injected late gate connection failure")

    if late:
        _hide_target_from_the_first_check(monkeypatch)
    monkeypatch.setattr(gate_locks, "_new_lock_connection", fail_tenant_lock_connection)
    response = _qr_post(client, space.pk, item.pk)

    assert (response.status_code, response.json()["code"]) == (503, "tenant_migration_gate_unavailable")
    assert response.json() == {
        "detail": "The source migration write gate is unavailable.", "code": "tenant_migration_gate_unavailable",
    }
    assert len(attempts) == (2 if late else 1)
    assert not QrCode.objects.filter(makerspace=space).exists()


def test_late_body_refusal_releases_global_writer_key_before_replay(monkeypatch):
    space = world("late-qr-release-writer", {"qr_management"})
    actor = make_member("late-qr-release-manager", space)
    client = bearer_client(actor)
    item = make_product(space)
    _lock(space, "frozen")
    replay = locked_request.locked_api_response
    replayed = []

    def check_writer_key(request, match, targets, refusal, payload, *, original=None):
        assert original is not None
        # The Django connection is distinct from the dedicated boundary holder.
        with transaction.atomic():
            assert gate_locks.try_acquire_exclusive(gate_locks.UNSCOPED_WRITER_LOCK_KEY) is True
        replayed.append(targets)
        return replay(request, match, targets, refusal, payload, original=original)

    _hide_target_from_the_first_check(monkeypatch)
    # The middleware reaches it through the payment report, which holds its own name for it.
    monkeypatch.setattr(unbooked_refused, "locked_api_response", check_writer_key)
    _assert_post_response(_qr_post(client, space.pk, item.pk), 423, FROZEN)
    assert replayed == [(space.pk,)]
    assert not QrCode.objects.filter(makerspace=space).exists()


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("state,code", LOCKS)
def test_late_body_target_requires_scope_and_route_authority(kind, state, code):
    space = world("late-qr-target", {"qr_management"})
    actor = make_member("late-qr-manager", space)
    limited = make_member("late-qr-event-manager", space, membership_role="event_manager")
    item = make_product(space)
    reader = _bearer(_token(kind, actor, space, ["staff:read"], session=bearer_client(actor, recent=True)))
    writer = _bearer(_token(kind, actor, space, ["staff:write"], session=bearer_client(actor, recent=True)))
    limited_writer = _bearer(_token(kind, limited, space, ["staff:write"], session=bearer_client(limited, recent=True)))

    ordinary = _qr_post(reader, space.pk, item.pk)
    _assert_post_response(ordinary, 403, {
        "detail": "This token's scopes do not include staff routes.", "code": "permission_denied",
    })
    _lock(space, state)
    for client in (reader, limited_writer):
        locked = _qr_post(client, space.pk, item.pk)
        missing = _qr_post(client, MISSING, item.pk)
        _assert_same_refusal(locked, missing, 404, "not_found")
        _assert_post_response(locked, 404, NOT_FOUND)
    expected = READ_ONLY if code == "space_read_only" else FROZEN
    _assert_post_response(_qr_post(writer, space.pk, item.pk), 423, expected)
    assert not QrCode.objects.filter(makerspace=space).exists()


def test_late_multipart_refusal_renders_the_same_wire_response_as_missing(settings):
    origin = "https://locked-qr.example"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    settings.FILE_UPLOAD_MAX_MEMORY_SIZE = 0
    space = world("locked-multipart", {"qr_management"})
    owner = make_member("locked-multipart-owner", space)
    client = _bearer(_token("pat", owner, space, ["staff:read"], session=bearer_client(owner, recent=True)))
    product = make_product(space)
    _lock(space, "frozen")

    def post(target):
        return client.post("/api/v1/admin/qr/tools", {
            "makerspace_id": target,
            "product_id": product.pk,
            "attachment": SimpleUploadedFile("sample.txt", b"on disk", content_type="text/plain"),
        }, format="multipart", HTTP_ORIGIN=origin, HTTP_X_REQUEST_ID="qr-multipart-parity")

    locked, missing = post(space.pk), post(MISSING)
    _assert_same_refusal(locked, missing, 404, "not_found")
    _assert_post_response(locked, 404, NOT_FOUND)
    assert dict(locked.headers) == dict(missing.headers)
    assert locked["Access-Control-Allow-Origin"] == origin
    assert not QrCode.objects.filter(makerspace=space).exists()


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("state", [state for state, _ in LOCKS])
def test_valid_member_sessions_receive_the_exact_missing_response(native, state):
    space = world("locked-valid-session", {"membership"}, {"membership.volunteer_credit"})
    actor = make_user("locked-valid-session-actor")
    make_membership(actor, space)
    client = _native_member(actor, selected=space)[0] if native else bearer_client(actor)
    _lock(space, state)

    response = _member_post(client, space.pk)
    # The phone app names its space in a header, so any other space number is refused by that choice.
    status, body = (403, OTHER_SPACE) if native else (404, NOT_FOUND)
    _assert_same_refusal(response, _member_post(client, MISSING), status, body["code"])
    _assert_post_response(response, status, body, allow="GET, POST, HEAD, OPTIONS")
    assert response.content == json.dumps(body, separators=(",", ":")).encode()
    assert not VolunteerHourEntry.objects.filter(makerspace=space, member=actor).exists()


def test_nested_report_uses_a_missing_object_and_a_missing_space():
    space = world("locked-nested-report", {"reports"})
    other = world("locked-nested-report-other", {"reports"})
    report, _item = _returned_report(space, make_product(space))
    manager = bearer_client(make_member("locked-nested-report-manager", space))
    outsider = bearer_client(make_member("locked-nested-report-outsider", other))

    def triage(client, target, report_id):
        return client.post(reverse("problem-report-triage", args=[target, report_id]), {"outcome": "no_issue"},
                           format="json", HTTP_X_REQUEST_ID="nested-report-parity")

    ordinary_missing_report = triage(manager, space.pk, MISSING)
    _lock(space, "frozen")
    locked, missing = triage(outsider, space.pk, report.pk), triage(outsider, MISSING, MISSING)
    _assert_same_refusal(locked, missing, 404, "not_found")
    _assert_post_response(locked, 404, NOT_FOUND)
    assert dict(locked.headers) == dict(missing.headers)
    _assert_post_response(triage(manager, space.pk, report.pk), 423, FROZEN)
    # 733/1204 (1526): a missing report is the same not-found as a foreign one, locked or not.
    _assert_same_refusal(triage(manager, space.pk, MISSING), ordinary_missing_report, 404, "not_found")
    report.refresh_from_db()
    assert (report.outcome, report.resolved_at) == ("", None)


def test_locked_qr_scan_without_manage_qr_answers_like_an_unknown_code():
    space = world("locked-qr-scan", {"qr_management"})
    actor = make_member("locked-qr-scan-event-manager", space, membership_role="event_manager")
    token = _token("pat", actor, space, ["staff:write"], session=bearer_client(actor, recent=True))
    client = _bearer(token)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=make_product(space).pk)

    def scan(payload):
        return client.post("/api/v1/admin/qr/scan", {"payload": payload, "context": "issue"},
                           format="json", HTTP_X_REQUEST_ID="qr-scan-parity")

    _assert_post_response(scan(qr.payload), 403, {
        "detail": "You do not have permission to perform this action.", "code": "permission_denied"})
    _lock(space, "frozen")
    locked, unknown = scan(qr.payload), scan(uuid4().hex)
    # Decision 1672: without the right to scan, neither the lock nor the code itself is confirmed.
    _assert_same_refusal(locked, unknown, 403, "permission_denied")
    assert dict(locked.headers) == dict(unknown.headers)
    assert not QrScanEvent.objects.filter(qr_code=qr).exists()


def test_frozen_qr_scan_preserves_target_and_request_lookup_refusals():
    space = world("locked-qr-lookup", {"qr_management"})
    other = make_space("locked-qr-lookup-other")
    actor = make_member("locked-qr-lookup-manager", space)
    client = bearer_client(actor)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=make_product(space).pk)
    stale = QrCode.objects.create(makerspace=space, target_type="product", target_id=make_product(other).pk)
    local_request = HardwareRequest.objects.create(makerspace=space, requester=actor, requester_username=actor.username)
    foreign_request = HardwareRequest.objects.create(makerspace=other, requester=actor, requester_username=actor.username)

    def scan(payload, request_id):
        return client.post("/api/v1/admin/qr/scan", {
            "payload": payload, "context": "issue", "makerspace_id": space.pk, "request_id": request_id,
        }, format="json", HTTP_X_REQUEST_ID="qr-lookup-parity")

    unknown = uuid4().hex
    cases = [(stale.payload, MISSING), (unknown, local_request.pk),
             (qr.payload, MISSING), (qr.payload, foreign_request.pk)]
    ordinary = [scan(*case) for case in cases]
    _lock(space, "frozen")
    frozen = [scan(*case) for case in cases]

    for locked, open_response in zip(frozen[:2], ordinary[:2], strict=True):
        _assert_post_response(open_response, 404, NOT_FOUND)
        _assert_post_response(locked, 404, NOT_FOUND)
        assert locked.content == open_response.content == b'{"detail":"Not found.","code":"not_found"}'
        assert dict(locked.headers) == dict(open_response.headers)
    for locked, open_response in zip(frozen[2:], ordinary[2:], strict=True):
        for response in (locked, open_response):
            # Field-keyed DRF errors carry the code on the field, with no top-level wire code.
            assert (response.status_code, response.data["request_id"].code) == (400, "invalid")
            assert response.content == b'{"request_id":"Request belongs to a different makerspace."}'
        assert dict(locked.headers) == dict(open_response.headers)
    allowed = scan(qr.payload, local_request.pk)
    _assert_post_response(allowed, 423, FROZEN)
    assert allowed.content == json.dumps(FROZEN, separators=(",", ":")).encode()
    assert not QrScanEvent.objects.filter(makerspace=space).exists()


def test_frozen_request_submission_preserves_member_throttle_and_retry_after(monkeypatch):
    space = make_space("locked-member-throttle")
    actor = make_user("locked-member-throttle-actor")
    make_membership(actor, space)
    client = bearer_client(actor)
    monkeypatch.setattr(MemberPrincipalRateThrottle, "THROTTLE_RATES", {"public_request_submit": "1/min"})
    monkeypatch.setattr(MemberPrincipalRateThrottle, "timer", staticmethod(lambda: 1000))
    key = f"throttle_public_request_submit_member:{actor.pk}"
    cache.set(key, [1000], timeout=60)
    url = reverse("hardware_requests:request-submit", args=[space.slug])

    def submit():
        return client.post(url, {}, format="json", HTTP_X_REQUEST_ID="submission-throttle-parity")

    ordinary = submit()
    _lock(space, "frozen")
    locked = submit()
    _assert_same_refusal(locked, ordinary, 429, "throttled")
    assert dict(locked.headers) == dict(ordinary.headers)
    assert locked["Retry-After"] == "60"
    assert locked.json() == {
        "detail": "Request was throttled. Expected available in 60 seconds.", "code": "throttled",
    }
    assert cache.get(key) == [1000]
    assert not HardwareRequest.objects.filter(makerspace=space).exists()
    cache.delete(key)


def test_frozen_request_submission_throttles_native_member_without_recording_activity(monkeypatch):
    space = make_space("locked-native-throttle")
    actor = make_user("locked-native-throttle-actor")
    make_membership(actor, space)
    client, grant = _native_member(actor)
    grant.refresh_from_db()
    last_used_at = grant.last_used_at
    _lock(space, "frozen")
    monkeypatch.setattr(MemberPrincipalRateThrottle, "THROTTLE_RATES", {"public_request_submit": "1/min"})
    monkeypatch.setattr(MemberPrincipalRateThrottle, "timer", staticmethod(lambda: 1000))
    key = f"throttle_public_request_submit_member:{actor.pk}"
    cache.set(key, [1000], timeout=60)

    response = client.post(reverse("hardware_requests:request-submit", args=[space.slug]), {}, format="json")

    assert (response.status_code, response.json()["code"]) == (429, "throttled")
    assert response.content == b'{"detail":"Request was throttled. Expected available in 60 seconds.","code":"throttled"}'
    assert response["Retry-After"] == "60"
    assert cache.get(key) == [1000]
    grant.refresh_from_db()
    assert grant.last_used_at == last_used_at
    assert not DeviceActivityDay.objects.filter(grant=grant).exists()
    assert not HardwareRequest.objects.filter(makerspace=space).exists()
    cache.delete(key)


def test_frozen_signed_public_write_does_not_publish_last_seen(settings, monkeypatch):
    settings.API_CLIENT_AUTH_REQUIRED = True
    settings.APICLIENT_REQUIRE_NONCE = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space = make_space("locked-signed-observation")
    actor = make_user("locked-signed-member")
    make_membership(actor, space)
    manager = make_member("locked-signed-manager", space)
    api_client, secret = ApiClient.issue(
        label="Signed integration", makerspace=space, client_type="server",
        scopes=["public:write"], allowed_origins=["http://localhost:5000"],
    )
    fake_redis = FakeRedis()
    monkeypatch.setattr(telemetry, "get_redis_client", lambda: fake_redis)
    monkeypatch.setattr(telemetry, "cache", SimpleNamespace(degraded=False))
    _lock(space, "frozen")
    url = reverse("hardware_requests:request-submit", args=[space.slug])
    settings.HMAC_PROTECTED_PATH_PREFIXES = (url,)
    timestamp = str(int(time.time()))
    body = b"{}"
    message = b"\n".join([b"POST", url.encode(), timestamp.encode(), body])
    signature = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()

    def signed(person):
        return bearer_client(person).generic(
            "POST", url, body, content_type="application/json",
            HTTP_X_CLIENT_ID=api_client.client_id, HTTP_X_TIMESTAMP=timestamp, HTTP_X_SIGNATURE=signature,
        )

    _assert_post_response(signed(manager), 423, FROZEN)
    concealed = signed(actor)  # Decision 1672: an ordinary member is not told about the lock.
    assert (concealed.status_code, concealed.json()) == (404, NOT_FOUND)
    assert fake_redis.hashes == {}
    assert fake_redis.expiries == {}
    assert telemetry.flush_usage_observations(now=timezone.now() + timedelta(minutes=2), redis_client=fake_redis) == 0
    api_client.refresh_from_db()
    assert (api_client.last_seen_at, api_client.last_seen_ip) == (None, None)


def test_frozen_image_attachment_stops_before_external_storage_or_database_writes(monkeypatch):
    space = world("frozen-image-attach", {"public_inventory"})
    client = bearer_client(make_member("frozen-image-attach-manager", space))
    product = make_product(space)
    calls = []

    def finalize(key):
        calls.append(key)
        raise StorageUnavailable

    shared_boundary = gate_runtime.shared_boundary

    def reject_frozen_lock(target):
        assert target != space.pk, "A published freeze must refuse before waiting on the capture lock."
        return shared_boundary(target)

    monkeypatch.setattr("apps.inventory.public_image_storage.finalize_upload", finalize)
    _lock(space, "frozen")
    url = reverse("admin-inventory-image", args=[product.pk])
    body = {"object_key": f"items/{space.pk}/upload.png"}

    with monkeypatch.context() as refusal:
        refusal.setattr(gate_runtime, "shared_boundary", reject_frozen_lock)
        locked = client.put(url, body, format="json")
    _assert_post_response(locked, 423, FROZEN, allow="POST, PUT, DELETE, OPTIONS")
    assert calls == []
    product.refresh_from_db()
    assert product.image_key == ""
    assert not AuditLog.objects.filter(makerspace=space, action="inventory.image_attached").exists()

    SourceMigrationGate.objects.filter(makerspace=space).delete()
    open_response = client.put(url, body, format="json")
    assert (open_response.status_code, open_response.json()["code"]) == (503, "storage_unavailable")
    assert calls == [body["object_key"]]


@pytest.mark.parametrize("body_target", [False, True], ids=["path", "body"])
def test_frozen_admission_does_not_start_staff_mfa_grace(body_target):
    space = world("frozen-staff-grace", {"public_inventory", "qr_management"})
    actor = make_member("frozen-staff-grace-manager", space)
    product = make_product(space)
    client = bearer_client(actor, mfa=False)
    # Represent legacy elevated staff who have never opened their one-time grace.
    StaffMfaGrace.objects.filter(user=actor).delete()
    grace_audit = AuditLog.objects.filter(actor=actor, action="auth.staff_mfa_grace_started")
    previous_audits = grace_audit.count()
    _lock(space, "frozen")

    if body_target:
        _assert_post_response(_qr_post(client, space.pk, product.pk), 423, FROZEN)
    else:
        response = client.post(reverse("admin-inventory", args=[space.pk]), {"name": "Frozen"}, format="json")
        _assert_post_response(response, 423, FROZEN, allow="GET, POST, HEAD, OPTIONS")

    assert not StaffMfaGrace.objects.filter(user=actor).exists()
    assert grace_audit.count() == previous_audits


def test_missing_uuid_is_a_valid_capture_and_preserves_other_captures():
    space = world("locked-device-uuid", {"devices"})
    device = Device.objects.create(makerspace=space, kind=Device.Kind.GENERIC, name="Retained device")
    outsider = bearer_client(make_member("locked-device-outsider", make_space("device-uuid-other")))
    _lock(space, "frozen")

    def revoke(pk):
        return outsider.post(reverse("devices:admin-device-revoke", args=[pk]), format="json")

    missing, concealed = revoke(uuid4()), revoke(device.pk)
    _assert_same_refusal(concealed, missing, 404, "not_found")
    _assert_post_response(concealed, 404, NOT_FOUND)
    device.refresh_from_db()
    assert device.status == Device.Status.PENDING

    from apps.tenant_migration.locked_targets import missing_target

    for converter, original in (
        ("int", "42"), ("uuid", str(uuid4())), ("str", "current.code"),
        ("slug", "current-slug"), ("path", "directory/current"),
    ):
        route = path(f"<{converter}:makerspace_slug>/keep/<int:pk>/", lambda request: None)
        pattern = route.pattern
        url = f"{original}/keep/7/"
        match = route.resolve(url)
        request = RequestFactory().post(f"/{url}")
        request.resolver_match = match
        new_match, _data = missing_target(request, match, None)
        value = new_match.kwargs["makerspace_slug"]
        assert value != match.kwargs["makerspace_slug"]
        assert pattern.match(f"{value}/keep/7/") == ("", (), {"makerspace_slug": value, "pk": 7})
        assert isinstance(value, {"int": int, "uuid": UUID}.get(converter, str))
        assert new_match.kwargs["pk"] == 7
        assert request.resolver_match is match


def test_pledge_fallback_uses_route_missing_space_lookup():
    space = make_space("locked-pledge-target")
    outsider = bearer_client(make_user("locked-pledge-outsider"))
    _lock(space, "read_only")

    def pause(target):
        url = reverse("member-pledge", args=[target, 1])
        return outsider.post(url, {"action": "pause"}, format="json", HTTP_ACCEPT="application/json; indent=4")

    concealed, missing = pause(space.pk), pause(MISSING)
    _assert_same_refusal(concealed, missing, 404, "not_found")
    # A stranger is answered before the space is looked up, in the words every unrelated space gets.
    _assert_post_response(concealed, 404, {"detail": "Not found.", "code": "not_found"})
    assert concealed.content == b'{\n    "detail": "Not found.",\n    "code": "not_found"\n}'

    member = make_user("locked-pledge-member")
    make_membership(member, space)
    member_client = bearer_client(member)
    def pause_missing_pledge(target):
        return member_client.post(reverse("member-pledge", args=[target, MISSING]),
                                  {"action": "pause"}, format="json")

    _assert_same_refusal(pause_missing_pledge(space.pk), pause_missing_pledge(MISSING), 404, "not_found")


def test_inventory_watch_with_fields_validates_before_a_missing_space_lookup():
    space = make_space("locked-watch-validation")
    product = make_product(space)
    outsider = bearer_client(make_user("locked-watch-outsider"))
    _lock(space, "frozen")

    def watch(slug):
        return outsider.post(reverse("v1:public-inventory-watch", args=[slug, product.pk]),
                             {"unexpected": True}, format="json", HTTP_X_REQUEST_ID="watch-validation-parity")

    locked, missing = watch(space.slug), watch("locked-watch-missing")
    for response in (locked, missing):
        assert (response.status_code, response.json().get("code")) == (400, None)
        assert response.json() == {"non_field_errors": ["No contact details or other fields are accepted."]}
    assert locked.content == missing.content
    assert dict(locked.headers) == dict(missing.headers)


def _native_member(actor, selected=None):
    grant = device_grant(actor)
    access, _refresh, _family = issue_device_token_pair(actor, grant)
    client = _bearer(str(access))
    if selected is not None:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(selected.pk))
    return client, grant


@pytest.mark.parametrize("also_frozen", [False, True], ids=["suspended", "suspended-and-frozen"])
def test_suspension_notice_requires_valid_local_native_authority(also_frozen):
    space = world("paused-native", {"public_inventory", "membership"}, {"membership.volunteer_credit"})
    home = make_space("paused-native-other")
    manager = make_member("paused-native-manager", space)
    staff = client_for(manager, space, True)
    member = make_user("paused-native-member")
    make_membership(member, space)
    native_member, member_grant = _native_member(member, selected=space)
    outsider = make_user("paused-native-outsider")
    make_membership(outsider, home)
    native_outsider, _outsider_grant = _native_member(outsider)
    native_foreign_selection, _other_grant = _native_member(outsider, selected=home)
    delegated = [_bearer(_token(kind, member, space, ["account:write"])) for kind in ("pat", "oauth")]
    readers = [_bearer(_token(kind, member, space, ["account:read"])) for kind in ("pat", "oauth")]
    _lock(space, "suspended")
    if also_frozen:
        _lock(space, "frozen")

    inventory = staff.post(reverse("admin-inventory", args=[space.pk]), {"name": "Paused item"}, format="json")
    allow = "GET, POST, HEAD, OPTIONS"
    _assert_post_response(inventory, 423, PAUSED, allow=allow)
    # The paused space can no longer be chosen in the app, whichever space number the address names.
    _assert_same_refusal(_member_post(native_member, space.pk), _member_post(native_member, MISSING),
                         403, "permission_denied")
    _assert_post_response(_member_post(native_outsider, space.pk), 404, NOT_FOUND, allow=allow)
    pat, oauth = delegated
    _assert_post_response(_member_post(pat, space.pk), 404, NOT_FOUND, allow=allow)
    pat_reader, oauth_reader = readers
    for client in (oauth, oauth_reader):  # An app of the paused space is cut off for every target alike.
        response = _member_post(client, space.pk)
        _assert_same_refusal(response, _member_post(client, MISSING), 401, "authentication_failed")
        assert response.json()["detail"] == "This app connection is no longer active."
    for client in (pat_reader,):
        response = _member_post(client, space.pk)
        _assert_same_refusal(response, _member_post(client, MISSING), 403, "permission_denied")
        _assert_post_response(response, 403, {
            "detail": "This token's scopes do not include your account routes.", "code": "permission_denied",
        }, allow=allow)
    _assert_same_refusal(_member_post(native_foreign_selection, space.pk),
                         _member_post(native_foreign_selection, MISSING), 403, "permission_denied")
    member_grant.refresh_from_db()
    assert member_grant.status == DeviceGrant.Status.ACTIVE
    revoke_device_grant(member_grant)
    revoked = _member_post(native_member, space.pk)
    assert (revoked.status_code, revoked.json()["code"]) == (401, "authentication_failed"), revoked.content
    assert revoked.json() == {"detail": "Device authorization is no longer active.", "code": "authentication_failed"}
    assert revoked["WWW-Authenticate"] == 'Bearer realm="api"'
    assert revoked["Allow"] == allow


@pytest.mark.parametrize("kind", ["web", "native", "pat", "oauth"])
def test_lock_admission_spends_one_credential_budget_and_records_only_ordinary_refusals(kind, settings, monkeypatch):
    space = world("locked-auth-activity", {"qr_management", "bulk_import"})
    actor = make_member("locked-auth-activity-manager", space)
    make_membership(actor, space)
    grant = credential = budget_key = None
    if kind == "native":
        client, grant = _native_member(actor)
    elif kind == "web":
        client = bearer_client(actor)
    else:
        token = _token(kind, actor, space, ["staff:write"], session=bearer_client(actor, recent=True))
        credential = (PersonalAccessToken.objects.get(token_digest=digest(token)) if kind == "pat"
                      else get_access_token_model().objects.get(token=token))
        from apps.apiclients import person_auth

        now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
        window = int(now.timestamp() // 60)
        monkeypatch.setattr(person_auth, "timezone", SimpleNamespace(now=lambda: now))
        budget_key = f"person-credential:{kind}:{credential.pk}:{window}"
        settings.PERSON_CREDENTIAL_RATE_PER_MINUTE = 3
        cache.set(budget_key, 1, timeout=120)
        client = _bearer(token)

    usage = {}
    monkeypatch.setattr("apps.apiclients.telemetry.get_redis_client", lambda: None)
    monkeypatch.setattr(channel_usage, "_local", usage)
    monkeypatch.setattr(channel_usage, "_local_flushed_at", [float("inf")])
    item = make_product(space)
    _lock(space, "frozen")

    def activity():
        return (
            list(WebSessionActivityDay.objects.filter(user=actor).order_by("pk").values()),
            list(DeviceActivityDay.objects.filter(grant__user=actor).order_by("pk").values()),
            list(DeviceGrant.objects.filter(user=actor).order_by("pk").values()),
            list(PersonalAccessToken.objects.filter(user=actor).order_by("pk").values()),
            dict(usage),
        )

    before = activity()
    if credential is None:
        url = reverse("hardware_requests:request-submit", args=[space.slug])
        missing = reverse("hardware_requests:request-submit", args=["no-such-activity-space"])
        # #162: a phone member session holds no staff right, so it is not told about the lock.
        _assert_post_response(client.post(url, {}, format="json"), *((423, FROZEN) if grant is None else (404, NOT_FOUND)))
        _assert_post_response(client.post(missing, {}, format="json"), 404, NOT_FOUND)
        outsider = make_user("locked-auth-activity-outsider")
        outsider_client = bearer_client(outsider) if grant is None else _native_member(outsider)[0]
        _assert_same_refusal(outsider_client.post(url, {}, format="json"),
                             outsider_client.post(missing, {}, format="json"), 404, "not_found")
        # A locked and a missing space are both refused before dispatch and leave the same trace: none.
        assert activity() == before
        assert not WebSessionActivityDay.objects.filter(user=outsider).exists()
        assert not DeviceActivityDay.objects.filter(grant__user=outsider).exists()
        SourceMigrationGate.objects.filter(makerspace=space).delete()
        ordinary = client.post(url, {}, format="json")
        assert 400 <= ordinary.status_code < 429, ordinary.content
        assert sum(usage.values()) == 1
        if grant is None:
            assert WebSessionActivityDay.objects.filter(user=actor, makerspace=space).count() == 1
        else:
            assert DeviceActivityDay.objects.filter(grant=grant).count() == 1
            assert DeviceGrant.objects.get(pk=grant.pk).last_used_at > grant.last_used_at
        return

    path, body, _success = write_route(space, "bulk_import")
    _assert_post_response(client.post(path, body, format="json"), 423, FROZEN)
    _assert_post_response(_qr_post(client, space.pk, item.pk), 423, FROZEN)
    assert cache.get(budget_key) == 3
    assert activity() == before

    early_exhausted = client.post(path, body, format="json")
    exhausted = _qr_post(client, space.pk, item.pk)
    assert cache.get(budget_key) == 5
    assert activity() == before
    missing = _qr_post(client, MISSING, item.pk)
    early_missing_path = path.replace(f"/makerspace/{space.pk}/", f"/makerspace/{MISSING}/")
    early_missing = client.post(early_missing_path, body, format="json")
    _assert_same_refusal(early_exhausted, early_missing, 429, "throttled")
    _assert_same_refusal(exhausted, missing, 429, "throttled")
    assert exhausted.json() == {
        "detail": "Request was throttled. Expected available in 60 seconds.", "code": "throttled",
    }
    assert exhausted["Retry-After"] == missing["Retry-After"] == "60"
    assert cache.get(budget_key) == 7
    assert activity() == before
