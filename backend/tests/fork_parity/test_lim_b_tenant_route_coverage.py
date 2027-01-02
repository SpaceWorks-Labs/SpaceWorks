"""Decision 1672: write concealment and coverage from the live URLconf."""

from unittest.mock import create_autospec
from dataclasses import replace
import hashlib
import hmac
from io import StringIO
import re
import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from django.core.management import call_command
from django.db import connection, transaction
from django.http import HttpResponse
from django.urls import include, path, resolve, reverse
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.routers import SimpleRouter
from rest_framework.test import APIClient
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from apps.accounts.models import User
from apps.apiclients import scope_registry
from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
from apps.tenant_migration import locked_request, locked_targets, middleware
from apps.tenant_migration.http_tenant_authority_types import WriteAuthority
from apps.tenant_migration.http_tenant_checks import check_tenant_write_authority
from apps.tenant_migration.http_tenant_coverage import tenant_write_coverage, tenant_write_operations
from apps.tenant_migration.http_tenant_registry import SELF_CONCEALING_ROUTES
from apps.tenant_migration.http_tenant_write_authority import DECLARATIONS
from tests.accounts.account_factories import make_membership, make_staff
from tests.makerspaces.test_self_concealing_writes_2447 import SERVICES
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.return_helpers import make_product, make_space, make_user
from tests.stage4.helpers import bearer_client


class _PutOnly(APIView):
    http_method_names = ["put"]

    def put(self, request, **kwargs):
        return HttpResponse(status=204)

    post = put


class _RoutedWrite(ViewSet):
    http_method_names = ["post", "patch"]

    def create(self, request, **kwargs):
        return HttpResponse(status=204)

    partial_update = destroy = create


def _function_view(request, **kwargs):
    return HttpResponse(status=204)


router = SimpleRouter()
router.register("records", _RoutedWrite, basename="coverage-record")
urlpatterns = [
    path("api/v1/nested/", include(([
        path("spaces/<int:makerspace_id>/", include(router.urls)),
        path("spaces/<int:makerspace_id>/settings", _PutOnly.as_view()),
        path("spaces/<int:makerspace_id>/function", _function_view, name="coverage-function"),
        path("tokens/<uuid:public_token>", _PutOnly.as_view(), name="coverage-token"),
    ], "coverage"), namespace="coverage")),
]


def test_coverage_command_and_system_check_derive_exact_methods(settings, monkeypatch):
    settings.ROOT_URLCONF = __name__
    monkeypatch.setitem(DECLARATIONS, ("coverage:coverage-record-list", "POST"), WriteAuthority(
        authority=None, reason="The test operation requires tenant membership.",
    ))
    registry = dict(scope_registry.SCOPE_REGISTRY)
    registry["coverage:coverage-token", "PUT"] = scope_registry.ScopeRegistryEntry(
        frozenset({"public:write"}), scope_registry.TARGET_TENANT_TOKEN,
    )
    monkeypatch.setattr(scope_registry, "SCOPE_REGISTRY", registry)

    declared, default_concealed, unresolvable = tenant_write_coverage()
    assert (declared, default_concealed) == (1, 2)
    assert [operation.key for operation in unresolvable] == [
        ("coverage:coverage-function", "<unknown method>"), ("coverage:coverage-token", "PUT"),
    ]
    assert [(error.id, error.msg) for error in check_tenant_write_authority(app_configs=None)] == [
        ("tenant_migration.E013",
         "Tenant write <unknown method> coverage:coverage-function cannot resolve its tenant before dispatch."),
        ("tenant_migration.E013",
         "Tenant write PUT coverage:coverage-token cannot resolve its tenant before dispatch."),
    ]
    stdout = StringIO()
    call_command("tenant_route_coverage", stdout=stdout)
    assert stdout.getvalue().splitlines() == [
        "<unknown method> coverage:coverage-function /api/v1/nested/spaces/<int:makerspace_id>/function",
        "PUT coverage:coverage-token /api/v1/nested/tokens/<uuid:public_token>",
        "DECLARED=1", "DEFAULT_CONCEALED=2", "UNRESOLVABLE=2", "UNCOVERED=2",
    ]


def test_live_urlconf_has_no_unresolvable_tenant_writes():
    assert check_tenant_write_authority() == []


@pytest.fixture(scope="module")
def locked_tenant(django_db_setup, django_db_blocker):
    from apps.separability.registry import runtime_active
    from tests.completeness.test_bulk_lookup_contract import _row as bulk_row
    from tests.fork_parity.test_lim_b_api_tenant_routes import _legacy_target

    with django_db_blocker.unblock(), transaction.atomic():
        bulk_apps = {app for app in ("bookings", "events") if runtime_active(app)}
        space = make_space("lim-b5-locked")
        space.enabled_modules = sorted(set(space.enabled_modules or ()) | {"public_inventory", "request_workflow"} | bulk_apps)
        space.enabled_features = sorted(set(space.enabled_features) | {"events.account_registration"})
        space.save(update_fields=["enabled_modules", "enabled_features"])
        other = make_space("lim-b5-other")
        member = make_user("lim-b5-member", role=User.Role.REQUESTER)
        make_membership(member, space)
        outsider = make_staff(other, username="lim-b5-foreign-staff")
        manager = make_staff(space, username="lim-b5-manager")
        inventory_staff = make_staff(space, username="lim-b5-inventory", role_slug="inventory_manager")
        recent_manager = bearer_client(manager, recent=True)
        product = make_product(space)
        rows = [product, _legacy_target(space, "request", manager), _legacy_target(space, "category", manager),
                _legacy_target(space, "asset", manager), _legacy_target(space, "machine_document", manager)]
        rows.append(rows[-1].machine)
        for target, app in (("room", "bookings"), ("event", "events"), ("series", "events"), ("shop_product", "shop")):
            if runtime_active(app):
                rows.append(_legacy_target(space, target, manager))
        kinds = ["requests"]
        if "bookings" in bulk_apps:
            kinds.append("bookings")
        if "events" in bulk_apps:
            kinds.append("event-registrations")
        bulk_rows = {kind: bulk_row(kind, space, member, manager) for kind in kinds}
        _lock(space, "frozen")
        try:
            yield SimpleNamespace(
                space=space, product=product, objects={row._meta.label_lower: row for row in rows},
                member=member, outsider=outsider,
                inventory_staff=inventory_staff, manager=manager, manager_client=recent_manager, bulk_rows=bulk_rows,
            )
        finally:
            transaction.set_rollback(True)


def _assert_no_db_write(execute, sql, params, many, context):
    write_sql = r'\b(?:INSERT\s+INTO\b|UPDATE\s+(?:"|\w+\s+SET\b)|DELETE\s+FROM\b|TRUNCATE\b|MERGE\s+INTO\b)'
    assert not re.search(write_sql, sql, re.I), sql
    return execute(sql, params, many, context)


def _assert_same_missing(missing, concealed, code="not_found"):
    assert (missing.status_code, missing.json().get("code")) == (404, code), missing.content
    assert (concealed.status_code, concealed.json().get("code")) == (404, code), concealed.content
    assert concealed.content == missing.content
    _assert_same_headers(missing, concealed)


def _assert_same_headers(missing, concealed):
    for header in ("Allow", "WWW-Authenticate", "Content-Type", "Content-Language", "Vary", "Retry-After",
                   "Access-Control-Allow-Origin", "Cache-Control", "Referrer-Policy", "Set-Cookie"):
        assert concealed.get(header) == missing.get(header), header
    assert concealed.cookies == missing.cookies


def _object_address(operation, objects):
    declaration = operation.declaration
    name = (operation.name or "").rsplit(":", 1)[-1]
    if declaration.resolver == "object":
        capture, model, field, _ = declaration.selector
    elif declaration.resolver == "origin" and name in MODEL_LOOKUPS:
        capture = "product_pk" if "<int:product_pk>" in operation.route else "pk"
        model, _ = MODEL_LOOKUPS[name]
        field = "pk"
    else:
        return None, None
    row = objects.get(model.lower())
    return (capture, getattr(row, field)) if row is not None else (None, None)


def _operation_path(operation, tenant, address, object_address):
    object_capture, object_value = object_address

    def capture(match):
        converter, name = match.groups()
        if name == "makerspace_slug":
            return tenant.slug if address == tenant.pk else "lim-b5-missing"
        if name == object_capture and address == tenant.pk:
            return str(object_value)
        return str(UUID(int=address) if converter == "uuid" else address)

    return "/" + re.sub(r"<(?:(\w+):)?(\w+)>", capture, operation.route).lstrip("/")


def _assert_bulk_concealment(operation, world, monkeypatch):
    # Bulk admission happens in the real view's initial() after it parses the row IDs.
    name = operation.name.rsplit(":", 1)[-1]
    kind = name.removeprefix("admin-bulk-")
    decision = "accept" if kind == "requests" else "approve"
    path = reverse(name, args=[decision])
    match = resolve(path)
    assert match.route == operation.route
    sentinel = Mock(side_effect=AssertionError("Refusal reached the bulk write handler"))
    monkeypatch.setattr(match.func.cls, "post", sentinel)
    row_id = world.bulk_rows[kind].pk
    assert not type(world.bulk_rows[kind]).objects.filter(pk=MISSING).exists()
    for actor in (world.member, world.outsider, world.manager):
        client = APIClient()
        client.force_authenticate(user=actor)
        with connection.execute_wrapper(_assert_no_db_write):
            missing = client.post(path, {"ids": [MISSING]}, format="json")
            concealed = client.post(path, {"ids": [row_id]}, format="json")
        if actor == world.member:
            _assert_same_missing(missing, concealed)
            continue
        bodies = []
        for response, expected_id in ((missing, MISSING), (concealed, row_id)):
            body = response.json()
            assert (response.status_code, body.get("code"), body.get("cause")) == (409, "bulk_failed", "not_found"), body
            assert int(body.pop("failed_id")) == expected_id
            bodies.append(body)
        assert bodies[0] == bodies[1]
        _assert_same_headers(missing, concealed)
    sentinel.assert_not_called()


def _assert_handler_conceals(operation, world, monkeypatch):
    """These writes are refused by their own handler, not before it: the gate refusing first would answer a
    hidden space faster than a missing one. So the real handler runs, and what may not be reached is the write."""
    for module, name in SERVICES:
        monkeypatch.setattr(module, name, Mock(side_effect=AssertionError("Refusal reached " + name)))
    address = "/" + operation.route.replace("<int:event_id>", "1")
    for actor in (make_user("lim-b5-self-stranger"), world.outsider):
        client = APIClient()
        client.force_authenticate(user=actor)
        with connection.execute_wrapper(_assert_no_db_write):
            missing = client.post(address.replace("<int:makerspace_id>", str(MISSING)), {}, format="json")
            concealed = client.post(address.replace("<int:makerspace_id>", str(world.space.pk)), {}, format="json")
        if actor.account_kind == "member":
            _assert_same_missing(missing, concealed)
        else:  # a staff account is refused as such before any space is looked at
            assert (concealed.status_code, concealed.content) == (missing.status_code, missing.content)
            assert missing.status_code in {403, 404}
            _assert_same_headers(missing, concealed)


@pytest.mark.django_db
@pytest.mark.parametrize("operation", [
    pytest.param(operation, id=f"{operation.method} {operation.route}") for operation in tenant_write_operations()
])
def test_tenant_writes_conceal_before_dispatch(operation, locked_tenant, settings, monkeypatch):
    """Check common admission for every live route with two real account types."""
    assert operation.resolvable
    if operation.declaration.resolver == "bulk":
        _assert_bulk_concealment(operation, locked_tenant, monkeypatch)
        return
    space = locked_tenant.space
    if operation.name.rsplit(":", 1)[-1] in SELF_CONCEALING_ROUTES:
        _assert_handler_conceals(operation, locked_tenant, monkeypatch)
        return
    object_address = _object_address(operation, locked_tenant.objects)
    locked = _operation_path(operation, space, space.pk, object_address)
    absent = _operation_path(operation, space, MISSING, object_address)
    match = resolve(locked)
    assert match.route == operation.route
    assert match.view_name == (operation.name or match.view_name)
    view_class = match.func.cls
    method = operation.method.lower()
    handler = (getattr(match.func, "actions", None) or {}).get(method, method)

    sentinel = Mock(side_effect=AssertionError("Refusal reached the write handler"))
    monkeypatch.setattr(view_class, handler, sentinel)
    monkeypatch.setattr(view_class, "permission_classes", [AllowAny])
    monkeypatch.setattr(view_class, "throttle_classes", [])
    monkeypatch.setattr(view_class, "initial", APIView.initial)
    # Adapter views read the signed device here; this matrix signs in a person.
    monkeypatch.setattr(view_class, "check_permissions", APIView.check_permissions)
    monkeypatch.setattr(view_class, "handle_exception", APIView.handle_exception)
    monkeypatch.setattr(view_class, "finalize_response", APIView.finalize_response)
    monkeypatch.setattr(locked_targets, "refuse_missing_target", Mock(side_effect=NotFound()))
    monkeypatch.setattr(locked_request, "admits_station_pin", create_autospec(locked_request.admits_station_pin, return_value=False))
    if match.url_name in {"kiosk-replay-prepare", "kiosk-replay-execute"}:
        monkeypatch.setattr(view_class, "locked_admission_actor", lambda view, targets: view.request.user)
    if operation.authority is not None:
        deny = Mock(side_effect=PermissionDenied())
        monkeypatch.setitem(DECLARATIONS, operation.key, replace(operation.authority, check=deny))
    if operation.declaration.resolver not in {"id", "slug"} and object_address[0] not in match.kwargs:
        # This matrix exercises every routing decision. Domain-specific ownership
        # ownership is resolved against real rows for the seeded models.
        monkeypatch.setattr(middleware, "resolve_tenant_targets", lambda request, *_args: {
            int(request.headers["X-Test-Target"])
        })
    settings.API_CLIENT_AUTH_REQUIRED = False
    for actor in (locked_tenant.member, locked_tenant.outsider):
        client = APIClient()
        client.force_authenticate(user=actor)
        with connection.execute_wrapper(_assert_no_db_write):
            missing = client.generic(operation.method, absent, HTTP_X_TEST_TARGET=str(MISSING))
            concealed = client.generic(operation.method, locked, HTTP_X_TEST_TARGET=str(space.pk))
        _assert_same_missing(missing, concealed)
    sentinel.assert_not_called()


@pytest.mark.django_db
def test_manager_receives_notice_on_a_write_with_no_action_declaration(locked_tenant, monkeypatch):
    from apps.admin_api.api_client_settings_views import ApiIntegrationSettingsView

    assert ("admin-api-settings", "PATCH") not in DECLARATIONS
    view = Mock(side_effect=AssertionError("Locked API integration settings reached the handler"))
    monkeypatch.setattr(ApiIntegrationSettingsView, "patch", view)
    space = locked_tenant.space
    with connection.execute_wrapper(_assert_no_db_write):
        response = locked_tenant.manager_client.patch(reverse("admin-api-settings", args=[space.pk]), {}, format="json")
    assert (response.status_code, response.json()["code"]) == (423, "tenant_migration_quiesced"), response.content
    view.assert_not_called()


@pytest.mark.django_db
def test_default_conceals_real_product_from_its_inventory_manager(locked_tenant, monkeypatch):
    from apps.admin_api.views_inventory_products import InventoryDetailView

    assert ("admin-inventory-detail", "PATCH") not in DECLARATIONS
    client = bearer_client(locked_tenant.inventory_staff)
    sentinel = Mock(side_effect=AssertionError("Refused product update reached the handler"))
    monkeypatch.setattr(InventoryDetailView, "patch", sentinel)
    with connection.execute_wrapper(_assert_no_db_write):
        missing = client.patch(reverse("admin-inventory-detail", args=[MISSING]), {}, format="json")
        concealed = client.patch(reverse("admin-inventory-detail", args=[locked_tenant.product.pk]), {}, format="json")
    _assert_same_missing(missing, concealed)
    sentinel.assert_not_called()


@pytest.mark.django_db
def test_signed_client_and_ordinary_member_see_the_missing_tenant_response(locked_tenant, settings, monkeypatch):
    from apps.apiclients.models import ApiClient

    space = locked_tenant.space
    locked = reverse("hardware_requests:request-submit", args=[space.slug])
    missing = reverse("hardware_requests:request-submit", args=["lim-b5-missing"])
    settings.API_CLIENT_AUTH_REQUIRED = True
    settings.APICLIENT_REQUIRE_NONCE = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.HMAC_PROTECTED_PATH_PREFIXES = (locked, missing)
    integration, secret = ApiClient.issue(
        label="Concealment integration", makerspace=space, client_type="server", scopes=["public:write"],
        allowed_origins=["http://localhost:5000"],
    )
    match = resolve(locked)
    sentinel = Mock(side_effect=AssertionError("Signed request reached the locked handler"))
    monkeypatch.setattr(match.func.cls, "post", sentinel)
    client = bearer_client(locked_tenant.member)

    def send(path):
        timestamp = str(int(time.time()))
        message = f"POST\n{path}\n{timestamp}\n{{}}".encode()
        signature = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
        return client.generic(
            "POST", path, b"{}", content_type="application/json",
            HTTP_X_CLIENT_ID=integration.client_id, HTTP_X_TIMESTAMP=timestamp, HTTP_X_SIGNATURE=signature,
        )

    with connection.execute_wrapper(_assert_no_db_write):
        _assert_same_missing(send(missing), send(locked))
    sentinel.assert_not_called()
    integration.refresh_from_db()
    assert (integration.last_seen_at, integration.last_seen_ip) == (None, None)


@pytest.mark.django_db(transaction=True)  # setup writes commit one by one, so its locks do not outlive them
def test_public_pay_link_claim_resolves_the_locked_charge_before_dispatch(settings, monkeypatch):
    from apps.payments.pay_links import create_link
    from apps.payments.views_pay_links import PublicPayLinkClaimView
    from tests.l5_local.helpers import accountless, setup

    settings.API_CLIENT_AUTH_REQUIRED = False
    space, manager, _ = setup("lim-b5-pay-link", "billing.pay_links", "billing.offline_claims")
    payment = accountless(space, manager)
    _, token = create_link(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    _lock(space, "frozen")
    sentinel = Mock(side_effect=AssertionError("Refused pay link reached the claim handler"))
    monkeypatch.setattr(PublicPayLinkClaimView, "post", sentinel)
    client = APIClient()
    with connection.execute_wrapper(_assert_no_db_write):
        missing = client.post(reverse("pay-link-claim", args=["missing-token"]), {}, format="json")
        concealed = client.post(reverse("pay-link-claim", args=[token]), {}, format="json")
    _assert_same_missing(missing, concealed, "pay_link_invalid")
    sentinel.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["frozen", "read_only", "suspended"])
def test_local_staff_cannot_discover_the_lock_by_creating_a_machine_type(state, monkeypatch):
    from apps.admin_api.views_machine_types import MachineTypeListCreateView
    from apps.audit.models import AuditLog
    from apps.machines.models import MachineType
    space = make_space("lim-b4-machine-types")
    space.enabled_modules = sorted(set(space.enabled_modules or ()) | {"machines"})
    space.save(update_fields=["enabled_modules"])
    actor = make_staff(space, username="lim-b4-inventory-staff", role_slug="inventory_manager")
    client = bearer_client(actor)
    payload = {"name": "Router", "slug": "router"}
    missing = client.post(reverse("admin-machine-types", args=[MISSING]), payload, format="json")
    assert (missing.status_code, missing.json().get("code")) == (404, "not_found")

    _lock(space, state)
    types_before = list(MachineType.objects.filter(makerspace=space).values())
    audit_before = AuditLog.objects.filter(makerspace=space).count()
    handler = Mock(side_effect=AssertionError("The locked request reached machine type creation."))
    monkeypatch.setattr(MachineTypeListCreateView, "post", handler)
    concealed = client.post(reverse("admin-machine-types", args=[space.pk]), payload, format="json")

    assert (concealed.status_code, concealed.json().get("code")) == (404, "not_found")
    assert concealed.content == missing.content
    handler.assert_not_called()
    assert list(MachineType.objects.filter(makerspace=space).values()) == types_before
    assert AuditLog.objects.filter(makerspace=space).count() == audit_before
