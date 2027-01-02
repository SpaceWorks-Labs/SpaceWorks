"""Regression coverage for source-gate disclosure and REVIEW-1273e."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import connection
from django.test import RequestFactory
from django.urls import path, reverse
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.models import DeviceGrant
from apps.accounts.models_activity import DeviceActivityDay
from apps.apiclients import scope_registry
from apps.apiclients.scope_registry import _protected_prefixes, _urlconf_routes
from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.hardware_requests.models import HardwareRequest
from apps.tenant_migration import gate_locks, gate_runtime, middleware
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from tests.census.switches_census_D13 import world
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_member, make_product, make_space
from tests.stage4.helpers import bearer_client


pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    ("route", "payload", "field", "code"),
    [
        ("qr-boxes", {}, "label", "required"),
        ("qr-containers", {}, "label", "required"),
        ("qr-tools", {"product_id": 1, "asset_id": 2}, "non_field_errors", "invalid"),
        ("qr-external-assign", {"value": "label", "product_id": 1, "asset_id": 2}, "non_field_errors", "invalid"),
    ],
)
@pytest.mark.parametrize("state", ["frozen", "read_only", "suspended"])
def test_qr_creation_preserves_validation_and_conceals_foreign_tenants(route, payload, field, code, state):
    space = world("lim-b-qr-validation", {"qr_management"})
    manager = bearer_client(make_member("lim-b-qr-manager", space))
    keeper = bearer_client(make_member("lim-b-qr-keeper", space, membership_role="inventory_manager"))
    outsider = bearer_client(make_member("lim-b-qr-outsider", make_space("lim-b-qr-other")))
    url = reverse(route)
    audit_before = AuditLog.objects.filter(makerspace=space).count()

    ordinary = manager.post(url, {"makerspace_id": space.pk, **payload}, format="json")
    assert (ordinary.status_code, ordinary.data[field][0].code) == (400, code), ordinary.content
    missing = outsider.post(url, {"makerspace_id": MISSING, **payload}, format="json")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found"), missing.content

    _lock(space, state)
    locked = manager.post(url, {"makerspace_id": space.pk, **payload}, format="json")
    # Whoever runs the space is told of every lock (423), a pause too, so a wrong body reads as on any other day.
    assert (locked.status_code, locked.data[field][0].code) == (400, code), locked.content
    assert locked.content == ordinary.content
    if state == "suspended":
        # Staff without the whole space hear nothing of the pause: the answer is the one for a missing space.
        concealed = keeper.post(url, {"makerspace_id": space.pk, **payload}, format="json")
        absent = keeper.post(url, {"makerspace_id": MISSING, **payload}, format="json")
        assert (concealed.status_code, concealed.content) == (absent.status_code, absent.content)
    hidden = outsider.post(url, {"makerspace_id": space.pk, **payload}, format="json")
    assert (hidden.status_code, hidden.json()["code"]) == (404, "not_found"), hidden.content
    assert hidden.content == missing.content
    assert not QrCode.objects.filter(makerspace=space).exists()
    assert not Box.objects.filter(makerspace=space).exists()
    assert AuditLog.objects.filter(makerspace=space).count() == audit_before


def test_published_freeze_refuses_a_late_selection_without_waiting(monkeypatch):
    space = make_space("lim-b-late-selection")
    _lock(space, "frozen")
    request = RequestFactory().post("/api/v1/late-selection", HTTP_X_MAKERSPACE_ID=str(space.pk))
    request.selected_makerspace_id = space.pk

    def never_acquire(target):
        pytest.fail(f"Published freeze tried to acquire tenant lock {target}")

    with gate_locks.unscoped_writer_shared_boundary():
        monkeypatch.setattr(gate_runtime, "boundary_tenant_write", never_acquire)
        with pytest.raises(SourceMigrationGateClosed) as raised:
            gate_runtime.assert_request_write_allowed(request)

    response = middleware._locked_response(raised.value)
    payload = json.loads(response.content)
    assert (response.status_code, payload["code"]) == (423, "tenant_migration_quiesced")
    assert payload["purpose"] == "migration"


def test_qr_resolve_without_scanner_authority_conceals_the_frozen_tenant():
    space = world("lim-b-qr-resolve", {"scanner", "qr_management"})
    event_manager = make_member("lim-b-qr-events", space, membership_role="event_manager")
    client = bearer_client(event_manager)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    url = reverse("qr-resolve")

    refused = client.post(url, {"payload": qr.payload}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied"), refused.content
    missing = client.post(url, {"payload": uuid4().hex}, format="json")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found"), missing.content

    _lock(space, "frozen")
    concealed = client.post(url, {"payload": qr.payload}, format="json")
    assert (concealed.status_code, concealed.json()["code"]) == (404, "not_found"), concealed.content
    assert concealed.content == missing.content
    assert not QrScanEvent.objects.filter(qr_code=qr).exists()


def test_selected_native_qr_refusal_records_neither_heartbeat_nor_activity():
    space = world("lim-b-native-activity", {"qr_management"})
    other = make_space("lim-b-native-other")
    actor = make_member("lim-b-native-scanner", space)
    client = client_for(actor, space, native=True)
    grant = DeviceGrant.objects.get(user=actor)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    foreign = HardwareRequest.objects.create(makerspace=other, requester=actor, requester_username=actor.username)
    _lock(space, "frozen")
    audit_before = AuditLog.objects.filter(makerspace=space).count()

    response = client.post(
        reverse("qr-scan"),
        {"payload": qr.payload, "context": "issue", "makerspace_id": space.pk, "request_id": foreign.pk},
        format="json",
    )

    assert (response.status_code, response.data["request_id"].code) == (400, "invalid"), response.content
    assert response.json() == {"request_id": "Request belongs to a different makerspace."}
    assert DeviceGrant.objects.get(pk=grant.pk).last_used_at == grant.last_used_at
    assert not DeviceActivityDay.objects.filter(grant=grant).exists()
    assert not QrScanEvent.objects.filter(qr_code=qr).exists()
    assert AuditLog.objects.filter(makerspace=space).count() == audit_before


def test_body_route_acquires_the_advisory_lock_outside_the_auth_transaction(monkeypatch):
    space = world("lim-b-qr-advisory", {"qr_management"})
    actor = make_member("lim-b-qr-advisory-manager", space)
    client = bearer_client(actor)
    product = make_product(space)
    acquire = gate_locks._BoundarySharedLock.acquire
    atomic_at_acquisition = []

    def observe(lock):
        if lock.makerspace_id == space.pk:
            atomic_at_acquisition.append(connection.in_atomic_block)
        return acquire(lock)

    monkeypatch.setattr(gate_locks._BoundarySharedLock, "acquire", observe)
    response = client.post(reverse("qr-tools"), {"makerspace_id": space.pk, "product_id": product.pk}, format="json")

    assert (response.status_code, response.json()["target_id"]) == (201, product.pk), response.content
    assert atomic_at_acquisition == [False]
    assert AuditLog.objects.filter(makerspace=space, actor=actor, action="qr.tool_created").count() == 1


class RouteProbe(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, **kwargs):
        raise NotFound()


urlpatterns = [
    path("api/v1/origin-probe/", RouteProbe.as_view(), name="lim-b-origin-probe"),
    path("api/v1/public/token-probe/<uuid:public_token>/", RouteProbe.as_view(), name="lim-b-token-probe"),
]


def test_origin_scoped_refusal_runs_concealment_before_dispatch(settings, monkeypatch):
    settings.ROOT_URLCONF = __name__
    settings.API_CLIENT_AUTH_REQUIRED = False
    space = make_space("lim-b-origin")
    _lock(space, "frozen")
    url = reverse("lim-b-origin-probe")
    client = APIClient()
    absent = client.post(url, {}, format="json")
    assert (absent.status_code, absent.json()["code"]) == (404, "not_found")

    monkeypatch.setattr(middleware, "origin_scoped_makerspace_id", lambda _request: space.pk)
    monkeypatch.setattr(RouteProbe, "post", lambda *args, **kwargs: pytest.fail("Locked handler ran"))
    concealed = client.post(url, {}, format="json")
    assert (concealed.status_code, concealed.json()["code"]) == (404, "not_found"), concealed.content
    assert concealed.content == absent.content


def test_new_registry_token_route_uses_the_early_gate(settings, monkeypatch):
    settings.ROOT_URLCONF = __name__
    settings.API_CLIENT_AUTH_REQUIRED = False
    space = make_space("lim-b-token")
    secret = uuid4()
    _lock(space, "frozen")
    name = "lim-b-token-probe"
    entry = scope_registry.ScopeRegistryEntry(frozenset({"public:write"}), scope_registry.TARGET_TENANT_TOKEN)
    monkeypatch.setattr(scope_registry, "SCOPE_REGISTRY", {(name, "POST"): entry})
    monkeypatch.setattr(
        scope_registry, "resolve_target",
        lambda request, _entry: (space, True) if request.resolver_match.kwargs["public_token"] == secret else (None, False),
    )
    client = APIClient()
    absent = client.post(reverse(name, args=[uuid4()]), {}, format="json")
    assert (absent.status_code, absent.json()["code"]) == (404, "not_found")
    monkeypatch.setattr(RouteProbe, "post", lambda *args, **kwargs: pytest.fail("Locked handler ran"))
    concealed = client.post(reverse(name, args=[secret]), {}, format="json")
    assert (concealed.status_code, concealed.json()["code"]) == (404, "not_found"), concealed.content
    assert concealed.content == absent.content


def test_live_protected_tenant_writes_have_registry_backed_early_resolution(monkeypatch):
    from django.urls import get_resolver

    _stale, missing = scope_registry.validate_registry()
    assert missing == []
    monkeypatch.setattr(middleware, "authoritative_route_resolution", lambda _request: (set(), False))
    monkeypatch.setattr(scope_registry, "resolve_target", lambda _request, _entry: (SimpleNamespace(pk=42), True))
    checked = set()
    for route, name, methods in _urlconf_routes(get_resolver().url_patterns):
        if not route.startswith(_protected_prefixes()):
            continue
        for method in methods - middleware.SAFE_METHODS:
            entry = scope_registry.lookup(name, method)
            if entry is None or entry.target_mode == scope_registry.TARGET_GLOBAL:
                continue
            request = RequestFactory().generic(method, "/")
            assert middleware._http_route_targets(request, SimpleNamespace(view_name=name)) == ({42}, True), (name, method)
            checked.add((name, method))
    assert ("hardware_requests:request-submit", "POST") in checked
