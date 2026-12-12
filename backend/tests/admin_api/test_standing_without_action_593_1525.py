"""Staff standing and action refusals under decision 593."""

from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.bookings.models import BookableSpace
from apps.boxes.models import QrCode, QrScanEvent
from apps.machines.models import Machine, MachineConsumable, MachineType
from apps.procurement.models import ToBuyItem
from tests.accounts.account_factories import grant_staff_role, make_staff
from tests.return_helpers import (
    authenticated_client, make_accepted_request, make_issued_request, make_product,
    make_return_evidence, make_space,
)

pytestmark = pytest.mark.django_db

MISSING = 999_999_999
DENIED = (403, "permission_denied")
NOT_FOUND = (404, "not_found")


def _client(space, role_slug, label):
    return authenticated_client(make_staff(
        space, username=f"rule-593-{label}", role_slug=role_slug, access_status="active",
    ))


@pytest.fixture
def workspace(monkeypatch):
    space, other = make_space("rule-593-home"), make_space("rule-593-away")
    space.enabled_modules = sorted(set(space.enabled_modules) | {
        "public_inventory", "staff_admin", "evidence_uploads", "machines", "bookings",
    })
    space.enabled_features = sorted(set(space.enabled_features) | {
        "loans.enabled", "inventory.tobuy", "machines.tobuy", "bookings.room_maintenance",
    })
    space.save(update_fields=["enabled_modules", "enabled_features"])

    uploader = make_staff(space, username="rule-593-uploader", access_status="active")
    photo = make_return_evidence(space, uploader)
    monkeypatch.setattr("apps.evidence.views.object_exists", lambda key: True)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", lambda key: "https://storage.test/private")
    product = make_product(
        space, total_quantity=5, available_quantity=4, needs_fix_quantity=1,
        reorder_point=4, reorder_quantity=3,
    )
    machine_type = MachineType.objects.create(makerspace=space, slug="rule-593-laser", name="Laser")
    machine = Machine.objects.create(makerspace=space, machine_type=machine_type, name="Laser")
    consumable = MachineConsumable.objects.create(machine=machine, measurement="grams", label="Resin", remaining=5)
    purchase = ToBuyItem.objects.create(
        makerspace=space, kind="printing", name="Resin", quantity=1, status="received",
        machine_type=machine_type, source_consumable=consumable,
    )
    room = BookableSpace.objects.create(makerspace=space, name="Workshop")
    return SimpleNamespace(space=space, other=other, product=product, purchase=purchase, photo=photo, room=room)


def _call(client, route, workspace, *, missing=False, subject_id=None):
    space_id = MISSING if missing else workspace.space.pk
    product_id = MISSING if missing else workspace.product.pk
    purchase_id = MISSING if missing else workspace.purchase.pk
    photo_id = MISSING if missing else workspace.photo.pk
    cases = {
        "admin-reorder-suggestions": ("get", [space_id], {}),
        "admin-reorder-draft": ("post", [space_id], {"product_id": subject_id or product_id}),
        "admin-needs-fix-action": ("post", [product_id], {"quantity": 1, "action": "repair"}),
        "admin-needs-fix-shelf": ("get", [], {"makerspace": space_id}),
        "procurement:to-buy-refill-consumable": ("post", [purchase_id], {"amount": "7.000"}),
        "evidence_admin:evidence-detail": ("get", [photo_id], {}),
        "procurement:to-buy-list": ("get", [space_id], {}),
        "admin-room-outage-impact": ("get", [space_id], {"room_id": subject_id or workspace.room.pk}),
    }
    method, args, data = cases[route]
    return getattr(client, method)(reverse(route, args=args), data, format="json")


def _result(response):
    body = response.json()
    return response.status_code, body.get("code") if isinstance(body, dict) else None


@pytest.mark.parametrize(
    "route,denied_role,allowed_role,success,disabled,off_code",
    [
        ("admin-reorder-suggestions", "machine_manager", "inventory_manager", 200,
         ("loans.enabled",), "module_disabled"),
        ("admin-reorder-draft", "machine_manager", "inventory_manager", 201,
         ("inventory.tobuy",), "capability_disabled"),
        ("admin-needs-fix-action", "machine_manager", "inventory_manager", 200,
         ("loans.enabled",), "module_disabled"),
        ("admin-needs-fix-shelf", "machine_manager", "inventory_manager", 200,
         ("loans.enabled",), "module_disabled"),
        ("admin-needs-fix-shelf", "event_manager", "inventory_manager", 200,
         ("loans.enabled",), "module_disabled"),
        ("procurement:to-buy-refill-consumable", "inventory_manager", "space_manager", 200,
         ("machines.tobuy",), "capability_disabled"),
        ("evidence_admin:evidence-detail", "machine_manager", "inventory_manager", 200,
         ("evidence_uploads",), "module_disabled"),
        ("procurement:to-buy-list", "event_manager", "space_manager", 200,
         ("inventory.tobuy", "machines.tobuy"), "capability_disabled"),
        ("procurement:to-buy-list", "booking_manager", "space_manager", 200,
         ("inventory.tobuy", "machines.tobuy"), "capability_disabled"),
        ("admin-room-outage-impact", "inventory_manager", "booking_manager", 200,
         ("bookings.room_maintenance", "bookings.room_repairs"), "capability_disabled"),
    ],
)
def test_refusal_order_and_authorized_route(workspace, route, denied_role, allowed_role, success, disabled, off_code):
    local = _client(workspace.space, denied_role, "local")
    outsider = _client(workspace.other, "space_manager", "outsider")
    allowed = _client(workspace.space, allowed_role, "allowed")

    assert _result(_call(local, route, workspace)) == DENIED
    hidden = _call(outsider, route, workspace)
    missing = _call(outsider, route, workspace, missing=True)
    assert _result(hidden) == _result(missing) == NOT_FOUND
    assert hidden.content == missing.content
    authorized_missing = _call(allowed, route, workspace, missing=True)
    assert _result(authorized_missing) == NOT_FOUND
    assert authorized_missing.content == missing.content

    field = "enabled_features" if "." in disabled[0] else "enabled_modules"
    original = getattr(workspace.space, field)
    setattr(workspace.space, field, sorted(set(original) - set(disabled)))
    workspace.space.save(update_fields=[field])
    cache.clear()
    assert _result(_call(local, route, workspace)) == (404, off_code)
    hidden_while_disabled = _call(outsider, route, workspace)
    assert _result(hidden_while_disabled) == NOT_FOUND
    assert hidden_while_disabled.content == missing.content

    setattr(workspace.space, field, original)
    workspace.space.save(update_fields=[field])
    cache.clear()
    assert _result(_call(allowed, route, workspace)) == (success, None)


def test_to_buy_list_is_empty_for_machine_manager_without_item_reach(workspace):
    client = _client(workspace.space, "machine_manager", "scoped")
    response = _call(client, "procurement:to-buy-list", workspace)
    assert (response.status_code, response.json()) == (200, [])


@pytest.mark.parametrize("role_slug", ["machine_manager", "event_manager"])
def test_unfiltered_needs_fix_shelf_still_checks_the_base_action(workspace, role_slug):
    client = _client(workspace.space, role_slug, "unfiltered")
    assert _result(client.get(reverse("admin-needs-fix-shelf"))) == DENIED


@pytest.mark.parametrize("route", ["admin-reorder-draft", "admin-room-outage-impact"])
def test_authorized_routes_conceal_a_subject_in_another_space(workspace, route):
    client = _client(workspace.space, "space_manager", "own-subjects")
    if route == "admin-reorder-draft":
        subject = make_product(workspace.other)
    else:
        subject = BookableSpace.objects.create(makerspace=workspace.other, name="Other workshop")
    foreign = _call(client, route, workspace, subject_id=subject.pk)
    missing = _call(client, route, workspace, subject_id=MISSING)
    assert _result(foreign) == _result(missing) == NOT_FOUND
    assert foreign.content == missing.content


def _assert_concealed(hidden, missing):
    assert _result(hidden) == _result(missing) == NOT_FOUND
    assert hidden.content == missing.content


@pytest.mark.parametrize(
    "route,denied_role,allowed_role,module,required_fields",
    [
        ("request-assign-box", "event_manager", "handover", "request_workflow", {"box_code"}),
        ("request-issue", "event_manager", "handover", "request_workflow", {"evidence_id"}),
        ("request-return-due", "handover", "inventory_manager", "request_workflow", {"return_due_at"}),
        ("request-return", "event_manager", "handover", "request_workflow",
         {"evidence_id", "box_code", "remark", "resolutions"}),
        ("guest-admin-request-return", "event_manager", "handover", "guest_handover",
         {"evidence_id", "box_code", "remark", "resolutions"}),
    ],
)
def test_handover_command_applies_593(route, denied_role, allowed_role, module, required_fields):
    space, other = make_space("rule-593-handover"), make_space("rule-593-handover-away")
    space.enabled_modules = sorted(set(space.enabled_modules) | {module})
    space.enabled_features = sorted(set(space.enabled_features) | {"loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])

    actor = make_staff(space, username="rule-593-handover-local", role_slug=denied_role, access_status="active")
    local = authenticated_client(actor)
    product = make_product(space)
    if route.endswith("return"):
        issued_by = make_staff(space, username="rule-593-handover-issuer", access_status="active")
        row = make_issued_request(space, issued_by, [(product, 1)])
    else:
        row = make_accepted_request(space, product, 1)
    foreign = make_accepted_request(other, make_product(other), 1)
    outsider = _client(other, "event_manager", "handover-outsider")
    allowed = _client(space, allowed_role, "handover-allowed")

    def post(client, pk):
        return client.post(reverse(f"hardware_requests:{route}", args=[pk]), {}, format="json")

    assert _result(post(local, row.pk)) == DENIED
    grant_staff_role(actor, other, role_slug="inventory_manager")
    assert _result(post(local, row.pk)) == DENIED
    _assert_concealed(post(outsider, row.pk), post(outsider, MISSING))
    _assert_concealed(post(allowed, foreign.pk), post(allowed, MISSING))

    enabled = space.enabled_modules
    space.enabled_modules = sorted(set(enabled) - {module})
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    off = post(local, row.pk)
    assert _result(off) == (404, "module_disabled")
    assert off.data["module"] == module
    _assert_concealed(post(outsider, row.pk), post(outsider, MISSING))

    space.enabled_modules = enabled
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    validation = post(allowed, row.pk)
    assert validation.status_code == 400
    assert {field: [error.code for error in errors] for field, errors in validation.data.items()} == {
        field: ["required"] for field in required_fields
    }


@pytest.mark.parametrize("pinned_external", [False, True], ids=["payload", "pinned-external-label"])
def test_qr_resolve_applies_593_after_scanner_gate(pinned_external):
    space, other = make_space("rule-593-resolve"), make_space("rule-593-resolve-away")
    modules = set(space.enabled_modules) | {"scanner", "qr_management"}
    space.enabled_modules = sorted(modules)
    space.save(update_fields=["enabled_modules"])

    def qr_for(owner):
        return QrCode.objects.create(
            makerspace=owner, target_type=QrCode.TargetType.PRODUCT, target_id=make_product(owner).pk,
            **({"source": QrCode.Source.EXTERNAL, "external_value": owner.slug} if pinned_external else {}),
        )

    qr, foreign = qr_for(space), qr_for(other)
    label = qr.external_value if pinned_external else qr.payload
    foreign_label = foreign.external_value if pinned_external else foreign.payload
    local = _client(space, "event_manager", "resolve-local")
    outsider = _client(other, "inventory_manager", "resolve-outsider")
    allowed = _client(space, "handover", "resolve-allowed")
    url = reverse("qr-resolve")

    def post(client, payload, owner=space):
        data = {"payload": payload}
        if pinned_external:
            data["makerspace_id"] = owner.pk
        return client.post(url, data, format="json")

    assert _result(post(local, label)) == DENIED
    _assert_concealed(post(outsider, label), post(outsider, "unknown"))
    _assert_concealed(post(allowed, foreign_label, other), post(allowed, "unknown", other))

    space.enabled_modules = sorted(modules - {"scanner"})
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    off = post(local, label)
    assert _result(off) == (404, "module_disabled")
    assert off.data["module"] == "scanner"
    _assert_concealed(post(outsider, label), post(outsider, "unknown"))
    assert not QrScanEvent.objects.filter(qr_code__in=[qr, foreign]).exists()

    space.enabled_modules = sorted(modules - {"qr_management"})
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    assert _result(post(local, label)) == DENIED
    resolved = post(allowed, label)
    assert _result(resolved) == (200, None)
    assert resolved.data["qr"]["id"] == qr.pk
    assert QrScanEvent.objects.get(qr_code=qr).context == QrScanEvent.Context.SCANNER_LOOKUP
