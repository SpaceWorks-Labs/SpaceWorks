"""Pre-dispatch tenant admission and URLconf drift coverage (decision 1665)."""

from unittest.mock import create_autospec
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import time, timedelta
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import ResolverMatch, get_resolver, path, resolve, reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Empty
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.views_claim import ClaimRedemptionView
from apps.audit.models import AuditLog
from apps.integrations import notification_cutover
from apps.shop.models_orders import ShopOrder
from apps.shop.views_member import MemberShopOrderCancelView
from apps.tenant_migration import (
    hidden_space_answers, http_tenant_registry, locked_request, locked_targets, middleware,
)
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_policy_http import HTTP_EXEMPTIONS
from apps.tenant_migration.http_tenant_authority import ACTION_CHECKS
from apps.tenant_migration.http_tenant_checks import check_api_tenant_routes
from apps.tenant_migration.http_tenant_registry import (
    MUTATING_READS, SAFE_METHODS, api_route_declarations, conceals_suspended_read,
)
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.return_helpers import make_space
from tests.shop.helpers import member, shop_space
from tests.stage4.helpers import bearer_client


def _unclassified(_request):
    return HttpResponse(status=204)


urlpatterns = [path("api/v1/unclassified", _unclassified, name="unclassified-test-route")]


def test_every_live_api_operation_has_a_tenant_declaration():
    assert check_api_tenant_routes() == []


def test_new_unclassified_api_pattern_fails_django_check(settings):
    settings.ROOT_URLCONF = __name__
    error, = check_api_tenant_routes()
    assert error.id == "tenant_migration.E010"
    assert error.msg == (
        "API route /api/v1/unclassified [function view] (unclassified-test-route) has no tenant declaration."
    )


def test_registered_api_operation_with_pending_parity_fails_django_check(monkeypatch):
    classify = http_tenant_registry.tenant_route

    def pending(route, name, method):
        declaration = classify(route, name, method)
        if (name, method) == ("admin-inventory-asset-detail", "PATCH"):
            return replace(declaration, parity_pending=True)
        return declaration

    monkeypatch.setattr(http_tenant_registry, "tenant_route", pending)
    error, = check_api_tenant_routes()
    assert error.id == "tenant_migration.E011"
    assert error.msg == (
        "API route /api/v1/admin/assets/<int:pk> [PATCH] "
        "(admin-inventory-asset-detail) has pending lock concealment parity."
    )


def test_lock_exemption_cannot_bypass_a_registered_action_check(monkeypatch):
    monkeypatch.setitem(HTTP_EXEMPTIONS, "admin-inventory-asset-detail", "Test exemption.")
    error, = check_api_tenant_routes()
    assert error.id == "tenant_migration.E012"
    assert error.msg == (
        "API route /api/v1/admin/assets/<int:pk> [PATCH] "
        "(admin-inventory-asset-detail) cannot run its pre-dispatch action check."
    )


def test_tenant_ownership_read_failure_refuses_before_dispatch(monkeypatch):
    from apps.makerspaces import origin_scope_routes

    request = RequestFactory().put(reverse("admin-machine-image", args=[42]), content_type="application/json")

    def unavailable(*args, **kwargs):
        raise DatabaseError("ownership query failed")

    def unexpected(*args, **kwargs):
        pytest.fail("Request dispatched without resolving tenant ownership")

    monkeypatch.setattr(origin_scope_routes, "_authoritative_route_targets", unavailable)
    monkeypatch.setattr(notification_cutover, "boundary", nullcontext)
    monkeypatch.setattr(middleware, "unscoped_writer_shared_boundary", nullcontext)
    response = middleware.SourceMigrationGateMiddleware(unexpected)(request)
    assert (response.status_code, json.loads(response.content)["code"]) == (503, "tenant_migration_gate_unavailable")


class _AbsentTargetView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def get(self, request):
        assert request.headers["X-Test-Target"] == "absent", "The locked handler ran"
        raise NotFound()

    post = put = patch = delete = get


def _concealment_cases():
    for route, name, method, declaration in api_route_declarations(get_resolver().url_patterns):
        if declaration is None or not declaration.tenant_scoped:
            continue
        concealed = name not in HTTP_EXEMPTIONS or name in MUTATING_READS
        if method in SAFE_METHODS and name not in MUTATING_READS:
            concealed = concealed and conceals_suspended_read(declaration, name)
        if concealed:
            yield pytest.param(route, name, method, declaration, id=f"{method} {route} ({name})")


@pytest.mark.parametrize(("route", "name", "method", "declaration"), [
    case for case in _concealment_cases() if case.values[2] in SAFE_METHODS
])
def test_tenant_route_dispatch_uses_early_gate(route, name, method, declaration, monkeypatch):
    """Exercise every declared route at the boundary with controlled ownership and state reads."""
    assert method, (route, name)
    *namespaces, url_name = name.split(":")
    match = ResolverMatch(_AbsentTargetView.as_view(), (), {}, url_name, namespaces=namespaces, route=route)
    monkeypatch.setattr(middleware, "resolve", lambda *args, **kwargs: match)
    # The stub match carries no path ids; a move archive's own-freeze pass (G2-10) reads the export row.
    monkeypatch.setattr(middleware, "move_download", lambda _match: False)
    monkeypatch.setattr(notification_cutover, "boundary", nullcontext)
    monkeypatch.setattr(middleware, "unscoped_writer_shared_boundary", nullcontext)
    monkeypatch.setattr(middleware, "origin_scoped_makerspace_id", lambda _request: None)
    monkeypatch.setattr(middleware, "_lifecycle_refusal", lambda exc, _targets: exc)
    monkeypatch.setattr(middleware, "Makerspace", SimpleNamespace(
        LifecycleState=SimpleNamespace(SUSPENDED="suspended"),
        objects=SimpleNamespace(filter=lambda **_kwargs: SimpleNamespace(exists=lambda: True)),
    ))
    monkeypatch.setattr(locked_request, "public_availability_queryset", lambda _rows: SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(values_list=lambda *_args, **_options: [42]),
    ))
    monkeypatch.setattr(locked_request, "servable_queryset", lambda: SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(count=lambda: 1),
    ))
    monkeypatch.setattr(locked_request, "admits_station_pin", create_autospec(locked_request.admits_station_pin, return_value=False))
    monkeypatch.setattr(locked_request, "missing_target", lambda _request, route, _original: (route, Empty))

    def absent_refusal(_view, _name):
        raise NotFound()

    monkeypatch.setattr(locked_targets, "refuse_missing_target", absent_refusal)

    def targets(request, resolved_match, resolved_declaration):
        assert resolved_match is match
        assert resolved_declaration == declaration
        return {42} if request.headers["X-Test-Target"] == "locked" else set()

    @contextmanager
    def frozen(tenant):
        assert tenant == 42
        raise SourceMigrationGateClosed("Frozen")
        yield

    monkeypatch.setattr(middleware, "resolve_tenant_targets", targets)
    # A 404 is asked once more whose space it names (a hidden space's refusals look missing).
    monkeypatch.setattr(hidden_space_answers, "resolve_tenant_targets", targets)
    monkeypatch.setattr(hidden_space_answers, "Makerspace", SimpleNamespace(  # paused or frozen, never archived
        objects=SimpleNamespace(filter=lambda *_args, **_kwargs: SimpleNamespace(exists=lambda: False)),
    ))
    monkeypatch.setattr(middleware, "boundary_tenant_write", frozen)
    monkeypatch.setattr(middleware, "refusal_detail", lambda exc, _view: str(exc))  # decision 2365 reads the imprint

    def dispatch(request):
        # The refusal is rendered by the second middleware, after the sign-in IP guard.
        response = middleware.SourceMigrationRefusalMiddleware(dispatch).process_view(request, match.func, (), {})
        if response is None:
            response = match.func(request)
        return response.render()

    gate = middleware.SourceMigrationGateMiddleware(dispatch)
    request_factory = RequestFactory()

    def response(target):
        request = request_factory.generic(method, "/api/v1/gate-matrix", headers={"X-Test-Target": target})
        request.user = AnonymousUser()
        return gate(request)

    absent = response("absent")
    concealed = response("locked")
    assert (absent.status_code, absent.data["code"]) == (404, "not_found")
    # The signed-download selector validates its credential before a frozen read;
    # the registry matrix stubs ownership, so exercise the authorized notice there.
    if declaration.resolver == "download" and method in SAFE_METHODS:
        assert (concealed.status_code, concealed.data["code"]) == (423, "tenant_migration_quiesced")
    else:
        assert (concealed.status_code, concealed.data["code"]) == (404, "not_found")
        assert concealed.content == absent.content


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("state", ["frozen", "read_only", "suspended"])
def test_claim_redemption_conceals_lock_before_body_handler(monkeypatch, state):
    space = make_space(f"lim-b2-claim-{state}")
    _lock(space, state)
    client = APIClient()
    url = reverse("auth-claim-redeem")
    absent = client.post(url, {"makerspace_slug": "missing-lim-b2", "code": "ABCDEF"}, format="json")
    assert (absent.status_code, absent.json()["code"]) == (404, "not_found")
    before = AuditLog.objects.count()

    def unexpected(*args, **kwargs):
        pytest.fail("Claim redemption handled a locked tenant")

    monkeypatch.setattr(ClaimRedemptionView, "post", unexpected)
    concealed = client.post(url, {"makerspace_slug": space.slug, "code": "ABCDEF"}, format="json")
    assert (concealed.status_code, concealed.json()["code"]) == (404, "not_found")
    assert concealed.content == absent.content
    assert AuditLog.objects.count() == before


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("state", ["frozen", "read_only", "suspended"])
def test_shop_order_cancel_checks_object_owner_before_handler(monkeypatch, state):
    space = shop_space(f"lim-b2-order-{state}")
    buyer = member(space)
    order = ShopOrder.objects.create(makerspace=space, buyer=buyer, currency="INR", pickup_code="LIMB2")
    _lock(space, state)
    client = bearer_client(buyer)
    absent = client.post(reverse("member-shop-order-cancel", args=[MISSING]), {}, format="json")
    assert (absent.status_code, absent.json()["code"]) == (404, "not_found")
    before = AuditLog.objects.filter(makerspace=space).count()

    def unexpected(*args, **kwargs):
        pytest.fail("Cancellation handled an order in a locked tenant")

    monkeypatch.setattr(MemberShopOrderCancelView, "post", unexpected)
    concealed = client.post(reverse("member-shop-order-cancel", args=[order.pk]), {}, format="json")
    assert (concealed.status_code, concealed.json()["code"]) == (404, "not_found")
    assert concealed.content == absent.content
    order.refresh_from_db()
    assert order.status == ShopOrder.Status.HELD
    assert AuditLog.objects.filter(makerspace=space).count() == before


@pytest.mark.django_db(transaction=True)
def test_invalid_device_signature_cannot_distinguish_frozen_device_from_missing_one(monkeypatch):
    from apps.devices.models import DeviceRequestNonce
    from apps.devices.views_heartbeat import DeviceHeartbeatView
    from tests.devices.helpers import active_device, generate_keypair, heartbeat, signed_headers

    space, _actor, _client, device_id, _private = active_device("lim-b2-signed-device")
    _lock(space, "frozen")
    wrong_private, _public = generate_keypair()
    absent = heartbeat(signed_headers(uuid4(), 1, wrong_private))
    assert (absent.status_code, absent.json()["code"]) == (401, "authentication_failed")
    before = DeviceRequestNonce.objects.filter(device_id=device_id).count()

    def unexpected(*args, **kwargs):
        pytest.fail("Heartbeat reached the handler with an invalid proof")

    monkeypatch.setattr(DeviceHeartbeatView, "post", unexpected)
    concealed = heartbeat(signed_headers(device_id, 1, wrong_private))
    assert (concealed.status_code, concealed.json()["code"]) == (401, "authentication_failed")
    assert concealed.content == absent.content
    assert DeviceRequestNonce.objects.filter(device_id=device_id).count() == before


@pytest.mark.django_db(transaction=True)
def test_bulk_request_conceals_frozen_row_before_running_batch(monkeypatch):
    from apps.admin_api.bulk_decisions import RequestBulkDecideView
    from apps.hardware_requests.models import HardwareRequest
    from tests.return_helpers import make_member

    space = make_space("lim-b2-bulk-requests")
    staff = make_member("lim-b2-bulk-manager", space)
    borrower = member(space)
    row = HardwareRequest.objects.create(
        makerspace=space, requester=borrower, requester_username=borrower.username,
        status=HardwareRequest.Status.PENDING_APPROVAL,
    )
    client = bearer_client(staff)
    url = reverse("admin-bulk-requests", args=["reject"])
    absent = client.post(url, {"ids": [MISSING], "reason": "Reviewed"}, format="json")
    assert (absent.status_code, absent.json()["code"], absent.json()["cause"]) == (409, "bulk_failed", "not_found")
    _lock(space, "frozen")
    before = AuditLog.objects.filter(makerspace=space).count()

    def unexpected(*args, **kwargs):
        pytest.fail("Bulk workflow reached a row in a frozen tenant")

    monkeypatch.setattr(RequestBulkDecideView, "post", unexpected)
    concealed = client.post(url, {"ids": [row.pk], "reason": "Reviewed"}, format="json")
    assert (concealed.status_code, concealed.json()["code"], concealed.json()["cause"]) == (409, "bulk_failed", "not_found")
    assert concealed.json() == {**absent.json(), "failed_id": row.pk}
    row.refresh_from_db()
    assert row.status == HardwareRequest.Status.PENDING_APPROVAL
    assert AuditLog.objects.filter(makerspace=space).count() == before


_IMAGE_METHODS = ("POST", "PUT", "DELETE")
_NESTED_LOAN_ROLES = {
    "hardware_requests:member-request-withdraw": "member",
    "hardware_requests:member-loan-renew": "member",
    "hardware_requests:staff-request-cancel": "handover",
    "hardware_requests:staff-loan-renew": "handover",
}
_LEGACY_TARGETS = {
    ("admin-inventory-asset-detail", "PATCH"): ("asset", "machine_manager"),
    ("admin-inventory-asset-fix-status", "POST"): ("asset", "machine_manager"),
    ("admin-inventory-asset-retire", "POST"): ("asset", "machine_manager"),
    ("admin-inventory-adjust-quantity", "POST"): ("product", "machine_manager"),
    ("admin-inventory-convert-tracking", "POST"): ("product", "machine_manager"),
    ("admin-needs-fix-action", "POST"): ("product", "machine_manager"),
    ("admin-category-detail", "PATCH"): ("category", "machine_manager"),
    ("admin-category-detail", "DELETE"): ("category", "machine_manager"),
    ("admin-machine-publicity", "PATCH"): ("machine", "machine_manager"),
    ("admin-machine-detail", "PATCH"): ("machine", "machine_manager"),
    ("admin-machine-downtime", "PATCH"): ("machine", "machine_manager"),
    ("admin-machine-document-detail", "DELETE"): ("machine_document", "machine_manager"),
    **{(name, "POST"): ("machine", "machine_manager") for name in (
        "admin-machine-set-status", "admin-machine-retire", "admin-machine-unretire", "admin-machine-usage",
        "admin-machine-error-logs", "admin-machine-document-presign", "admin-machine-documents",
    )},
    ("admin-machine-image", "POST"): ("machine", "machine_manager"),
    ("admin-machine-image", "PUT"): ("machine", "machine_manager"),
    ("admin-machine-image", "DELETE"): ("machine", "machine_manager"),
    **{("admin-inventory-image", method): ("product", "machine_manager") for method in _IMAGE_METHODS},
    **{(name, method): ("makerspace", "machine_manager")
       for name in ("admin-makerspace-logo", "admin-makerspace-cover") for method in _IMAGE_METHODS},
    ("website-origins", "PUT"): ("makerspace", "machine_manager"),
    **{("admin-event-image", method): ("event", "machine_manager") for method in _IMAGE_METHODS},
    **{("admin-event-series-image", method): ("series", "machine_manager") for method in _IMAGE_METHODS},
    **{("admin-shop-product-image", method): ("shop_product", "machine_manager") for method in _IMAGE_METHODS},
    ("admin-bookable-space-image-presign", "POST"): ("room", "machine_manager"),
    ("admin-bookable-space-image-finalize", "POST"): ("room", "machine_manager"),
    ("admin-bookable-space-image-delete", "DELETE"): ("room", "machine_manager"),
    ("admin-bookable-space-photos", "POST"): ("room", "machine_manager"),
    ("admin-bookable-space-photo-presign", "POST"): ("room", "machine_manager"),
    ("admin-bookable-space-photo-order", "PUT"): ("room", "machine_manager"),
    ("admin-bookable-space-photo", "PATCH"): ("room", "machine_manager"),
    ("admin-bookable-space-photo", "DELETE"): ("room", "machine_manager"),
    ("hardware_requests:request-accept", "POST"): ("request", "handover"),
    ("hardware_requests:request-reject", "POST"): ("request", "handover"),
    ("hardware_requests:request-assign-box", "POST"): ("request", "event_manager"),
    ("hardware_requests:request-issue", "POST"): ("request", "event_manager"),
    ("hardware_requests:request-return-due", "POST"): ("request", "handover"),
    ("hardware_requests:request-return", "POST"): ("request", "event_manager"),
    ("hardware_requests:request-declare-lost", "POST"): ("request", "event_manager"),
    ("hardware_requests:guest-admin-request-return", "POST"): ("request", "event_manager"),
    **{(name, "POST"): ("request", role) for name, role in _NESTED_LOAN_ROLES.items()},
}


def _action_concealment_cases():
    for case in _concealment_cases():
        _route, name, method, declaration = case.values
        if (target := _LEGACY_TARGETS.get((name, method))) is not None:
            yield pytest.param(name, method, declaration, *target, id=f"{method} {name}")


def test_each_legacy_action_check_has_a_live_parity_case():
    from apps.separability.registry import runtime_active

    optional_app = {"event": "events", "series": "events", "room": "bookings", "shop_product": "shop"}
    expected = {
        operation for operation, (target, _role) in _LEGACY_TARGETS.items()
        if target not in optional_app or runtime_active(optional_app[target])
    }
    assert set(ACTION_CHECKS) == set(_LEGACY_TARGETS)
    assert {(case.values[0], case.values[1]) for case in _action_concealment_cases()} == expected


def _legacy_target(space, target, actor):
    from apps.hardware_requests.models import HardwareRequest
    from apps.inventory.models import Category, InventoryAsset, TrackingMode
    from apps.machines.models import Machine, MachineDocument, MachineType
    from tests.return_helpers import make_product

    if target == "makerspace":
        return space
    if target == "room":
        from apps.bookings.models import BookableSpace

        return BookableSpace.objects.create(makerspace=space, name="Workshop")
    if target in {"event", "series"}:
        from apps.events.models import Event, EventSeries

        starts = timezone.now() + timedelta(days=1)
        if target == "event":
            return Event.objects.create(
                makerspace=space, title="Workshop", starts_at=starts, ends_at=starts + timedelta(hours=1),
            )
        return EventSeries.objects.create(
            makerspace=space, title="Workshop series", recurrence_timezone="UTC",
            dtstart_local_date=starts.date(), dtstart_local_time=time(12),
            recurrence_rule="FREQ=WEEKLY", duration_minutes=60,
        )
    if target == "shop_product":
        from apps.shop.models import ShopProduct

        return ShopProduct.objects.create(makerspace=space, name="Product", slug="product")
    if target == "category":
        return Category.objects.create(makerspace=space, name="Tools", slug="tools")
    if target in {"machine", "machine_document"}:
        kind = MachineType.objects.create(makerspace=space, slug="laser", name="Laser")
        machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Laser")
        if target == "machine":
            return machine
        return MachineDocument.objects.create(
            machine=machine, doc_type=MachineDocument.DocType.MANUAL, object_key="machines/lim-b3/manual.pdf",
            original_filename="manual.pdf", content_type="application/pdf",
        )
    if target == "request":
        return HardwareRequest.objects.create(
            makerspace=space, requester=actor, requester_username=actor.username,
            status=HardwareRequest.Status.PENDING_APPROVAL,
        )
    if target == "asset":
        product = make_product(space, tracking_mode=TrackingMode.INDIVIDUAL, total_quantity=1, available_quantity=1)
        return InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="LIM-B3")
    assert target == "product"
    return make_product(space)


_EVENT_ADDRESSED = frozenset({"admin-event-image", "admin-event-series-image"})


def _legacy_url(name, target_id, makerspace_id):
    if name in _NESTED_LOAN_ROLES:
        args = [makerspace_id, target_id]
    elif name == "admin-bookable-space-photo":
        args = [target_id, 1]
    else:
        args = [target_id]
    return reverse(name, args=args)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("state", ["frozen", "read_only", "suspended"])
@pytest.mark.parametrize(("name", "method", "declaration", "target", "denied_role"), list(_action_concealment_cases()))
def test_legacy_action_refuses_before_dispatch_with_exact_missing_response(
    name, method, declaration, target, denied_role, state, monkeypatch,
):
    from tests.accounts.account_factories import grant_staff_role, make_membership, make_staff
    from tests.return_helpers import make_user

    assert declaration.tenant_scoped and not declaration.parity_pending
    space = make_space("lim-b3-target")
    space.enabled_modules = sorted(set(space.enabled_modules or ()) | {
        "public_inventory", "asset_units", "machines", "request_workflow", "guest_handover", "events",
        "bookings", "shop",
    })
    space.enabled_features = sorted(set(space.enabled_features or ()) | {"loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    if denied_role == "member":
        actor = make_user("lim-b3-member")
        make_membership(actor, space)
        owner = make_user("lim-b3-loan-owner")
    else:
        actor = make_staff(space, username="lim-b3-denied", role_slug=denied_role)
        owner = actor
    if name in {"hardware_requests:request-accept", "hardware_requests:request-reject"}:
        # Pass the view's general review permission. The target's action is still absent.
        grant_staff_role(actor, make_space("lim-b3-other"))
    row = _legacy_target(space, target, owner)
    model_rows = type(row)._base_manager.filter(pk=row.pk)
    client = bearer_client(actor)
    send = getattr(client, method.lower())
    _lock(space, state)
    # Event and series ids in the path keep the uniform staff 403 for foreign and missing alike (506, 625).
    refusal = (403, "permission_denied") if name in _EVENT_ADDRESSED else (404, "not_found")
    absent = send(_legacy_url(name, MISSING, MISSING), {}, format="json")
    assert (absent.status_code, absent.json().get("code")) == refusal, absent.content
    before = list(model_rows.values())
    audit_before = AuditLog.objects.filter(makerspace=space).count()

    url = _legacy_url(name, row.pk, space.pk)

    def unexpected(*args, **kwargs):
        pytest.fail(f"{method} {name} dispatched against a locked space")

    monkeypatch.setattr(resolve(url).func.cls, method.lower(), unexpected)
    concealed = send(url, {}, format="json")
    assert (concealed.status_code, concealed.json().get("code")) == refusal, concealed.content
    assert concealed.content == absent.content
    assert list(model_rows.values()) == before
    assert AuditLog.objects.filter(makerspace=space).count() == audit_before


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(("state", "code"), [
    ("frozen", "tenant_migration_quiesced"), ("read_only", "space_read_only"),
])
def test_authorized_machine_image_lock_notice_precedes_storage(state, code, monkeypatch):
    from apps.inventory import public_image_storage
    from tests.accounts.account_factories import make_staff

    space = make_space("lim-b3-machine-lock-notice")
    space.enabled_modules = sorted(set(space.enabled_modules or ()) | {"machines"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space, username="lim-b3-machine-owner")
    machine = _legacy_target(space, "machine", manager)
    client = bearer_client(manager)
    _lock(space, state)
    before = AuditLog.objects.filter(makerspace=space).count()

    def unexpected(*args, **kwargs):
        pytest.fail("Storage was called during a locked image attachment")

    monkeypatch.setattr(public_image_storage, "finalize_upload", unexpected)
    response = client.put(
        reverse("admin-machine-image", args=[machine.pk]),
        {"object_key": f"machine/{space.pk}/photo.png"}, format="json",
    )
    assert (response.status_code, response.json().get("code")) == (423, code), response.content
    machine.refresh_from_db()
    assert machine.image_key == ""
    assert AuditLog.objects.filter(makerspace=space).count() == before
