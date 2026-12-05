"""QR aliases, role/status/tenant admission, replay and independent consumers."""
import pytest

from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.route_support_cx11b_g4 import send
from tests.inventory.qr_census_support_cx9_wp1r3c import (
    QR_CASES, actions, audit_cursor, operations, qr_request, rows, world,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_management, pytest.mark.area_scanner]
OPS = operations("qr")
MANAGERS = {"space_manager", "inventory_manager"}
ROLE_CASES = tuple((role.slug,) for role in ROLE_CATALOG) + (
    ("handover", "event_manager"), ("handover", "inventory_manager"))


def test_live_qr_resolver_has_a_reviewed_case_for_every_method_and_alias():
    assert set(OPS) == QR_CASES
    assert {role.slug for role in ROLE_CATALOG} == {
        "space_manager", "inventory_manager", "machine_manager", "event_manager",
        "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_every_live_qr_operation_has_exact_role_and_combination_admission(native, operation):
    space, _, _, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    for index, slugs in enumerate(ROLE_CASES):
        actor = staff_account(space, f"r3c-role-{index}", *slugs)
        client = role_client(actor, space, native, slugs == ("member",))
        before = rows()
        allowed = bool(set(slugs) & MANAGERS) or operation[0] == "qr-resolve" and "handover" in slugs
        with rolled_back():
            if allowed:
                response = send(client, method, url, body)
                assert response_pair(response) == (
                    200 if operation[0] in {"qr-resolve", "qr-print", "qr-revoke", "qr-rebind-target"} else 201, None)
            else:
                with no_domain_writes():
                    response = send(client, method, url, body)
                # 593(1)/733: staff standing without manage_qr/view_inventory is a 403 on the object routes (resolve, scan,
                # print, revoke, rebind); the create routes and non-staff (member, foreign) keep the concealing 404.
                staff_refusal = slugs != ("member",) and operation[0] in {
                    "qr-resolve", "qr-scan", "qr-print", "qr-revoke", "qr-rebind-target"}
                assert response_pair(response) == (
                    (403, "permission_denied") if staff_refusal or native and slugs == ("member",)
                    else (404, "not_found"))
                assert rows() == before
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
@pytest.mark.parametrize("status", ["restricted", "suspended"])
def test_every_qr_method_refuses_ineligible_staff_without_any_domain_write(native, operation, status):
    space, actor, client, product, target, qr = world(native)
    actor.access_status = status
    actor.save(update_fields=["access_status"])
    method, url, body = qr_request(operation, space, product, target, qr)
    before = rows()
    with no_domain_writes():
        response = send(client, method, url, body)
    assert response_pair(response) == ((401, f"account_{status}") if native else (403, "permission_denied"))
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_every_qr_operation_conceals_another_tenants_subject(native, operation):
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for
    space, _, _, product, target, qr = world(native)
    other = live_space("r3c-other", MODULE_KEYS)
    actor = staff_account(other, "r3c-other-manager", "space_manager")
    client = client_for(actor, other, native)
    method, url, body = qr_request(operation, space, product, target, qr)
    before = rows()
    with no_domain_writes():
        response = send(client, method, url, body)
    assert response_pair(response) == ((403, "permission_denied") if native else (404, "not_found"))
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_each_qr_operations_replay_has_exact_rows_and_audit_actions(native, operation):
    space, actor, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    name = operation[0]
    cursor = audit_cursor()
    product_rows = rows()["inventory.InventoryProduct"]
    for attempt in range(2):
        if name in {"qr-boxes", "qr-containers"}:
            body["label"] = f"Bac Ω {attempt}"
        before = rows()
        response = send(client, method, url, body)
        if name == "qr-revoke" and attempt:
            assert response_pair(response) == (400, None)
            assert response.data == ["QR code is already revoked."]
            assert rows() == before
            continue
        status = 200 if name in {"qr-resolve", "qr-print", "qr-revoke", "qr-rebind-target"} else 201
        if name == "qr-external-assign" and attempt:
            status = 200
        assert response_pair(response) == (status, None)
        expected = {
            "qr-boxes": ["qr.box_created"] * (attempt + 1),
            "qr-containers": ["qr.box_created"] * (attempt + 1),
            "qr-tools": ["qr.tool_created"] + ["qr.tool_reused"] * attempt,
            "qr-external-assign": ["qr.external_assigned"],
            "qr-resolve": ["qr.scanned"] * (attempt + 1),  # scan row and audit entry are recorded together
            "qr-scan": ["qr.scanned"] * (attempt + 1), "qr-print": [],
            "qr-revoke": ["qr.revoked"], "qr-rebind-target": ["qr.rebound"] * (attempt + 1),
        }[name]
        assert actions(cursor) == expected
        scans = list(QrScanEvent.objects.filter(qr_code=qr).order_by("pk").values_list("actor_id", "context"))
        context = {"qr-resolve": "scanner_lookup", "qr-scan": "inventory_check",
                   "qr-rebind-target": "reassignment"}.get(name)
        assert scans == ([(actor.pk, context)] * (attempt + 1) if context else [])
        if name in {"qr-boxes", "qr-containers"}:
            assert Box.objects.filter(makerspace=space).count() == attempt + 1
            box = Box.objects.get(pk=response.data["id"])
            assert QrCode.objects.filter(target_type="box", target_id=box.pk, payload=box.code).count() == 1
        elif name in {"qr-tools", "qr-external-assign"}:
            assert QrCode.objects.filter(target_id=target.pk, target_type="product").count() == 1
        elif name == "qr-rebind-target":
            qr.refresh_from_db()
            assert (qr.target_type, qr.target_id) == ("product", target.pk)
        elif name == "qr-revoke":
            qr.refresh_from_db()
            assert (qr.status, qr.revoked_at is not None) == ("revoked", True)
        elif name == "qr-print":
            assert response.data["payload"] == qr.payload
            assert rows() == before
    assert rows()["inventory.InventoryProduct"] == product_rows


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_each_qr_operation_survives_optional_consumer_removal_and_restore(native, operation):
    from apps.makerspaces.module_registry import BY_KEY
    space, _, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    # Registry membership is checked independently; these are the physical QR consumers.
    keys = {"asset_units", "containers", "qr_print_batches", "guest_handover", "devices"}
    assert keys <= BY_KEY.keys()
    for key in sorted(keys):
        before = rows()
        original = switch(space, key)
        for disabled in (True, False):
            if not disabled:
                switch(space, key, original=original)
            with rolled_back():
                response = send(client, method, url, body)
                assert response_pair(response) == (
                    200 if operation[0] in {"qr-resolve", "qr-print", "qr-revoke", "qr-rebind-target"} else 201, None)
            assert rows() == before
