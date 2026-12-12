"""All mounted QR batch consumers, exact 607 conflicts and durable generation effects."""
import io
import zipfile

import pytest

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.inventory.models import InventoryAsset
from apps.operations.models import QrPrintBatch
from tests.census.adapters.d10_completion_routes import QR_METHODS, QR_OWNER, concrete_path, family_routes
from tests.census.adapters.d10_factory import prepare
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.inventory.qr_census_support_cx9_wp1r3c import world
from tests.operations.test_qr_batch_census_cx9_wp1r3c import setup
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches, pytest.mark.area_qr_management,
              pytest.mark.area_asset_units]
ROUTES = family_routes(QR_OWNER)
CONSTRUCTORS = {
    ("QrPrintBatchListCreateView", "GET"): "qr-print-batches",
    ("QrPrintBatchListCreateView", "POST"): "qr-print-batches",
    ("QrPrintBatchDetailView", "GET"): "qr-print-batch-detail",
    ("QrPrintBatchItemView", "POST"): "qr-print-batch-items",
    ("QrPrintBatchDownloadView", "GET"): "qr-print-batch-download",
    ("AssetGenerateView", "POST"): "asset-generate", ("AssetQrView", "POST"): "asset-qr",
}


def construct(native, route):
    # Names select only the reusable domain facts. The outgoing HTTP path is
    # always bound from this exact mount, including newly added aliases.
    name = CONSTRUCTORS[(route.view_cls.__name__, route.method)]
    return setup(native, (name, route.method))


def test_qr_family_has_exact_mounted_methods_and_saved_states():
    assert {(r.view_cls.__name__, r.method) for r in ROUTES} == QR_METHODS
    assert set(CONSTRUCTORS) == QR_METHODS
    assert len({r.key for r in ROUTES}) == len(ROUTES)
    assert set(choices(QrPrintBatch)) == {"draft", "printed", "archived"}
    assert set(choices(QrCode)) == {"active", "revoked"}


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", ROUTES, ids=lambda r: r.key)
@pytest.mark.parametrize("state", choices(QrPrintBatch))
def test_every_mounted_batch_command_from_every_live_state(native, route, state):
    space, client, batch, item, qr, asset, _method, _url, body = construct(native, route)
    QrPrintBatch.objects.filter(pk=batch.pk).update(status=state)
    owner = route.view_cls.__name__
    pk = asset.product_id if owner == "AssetGenerateView" else asset.pk if owner == "AssetQrView" else batch.pk
    url = concrete_path(route, space, pk=pk)
    before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
    response = (client.get(url) if route.method == "GET" else client.post(url, body, format="json"))
    if owner in {"QrPrintBatchItemView", "AssetGenerateView"} and state != "draft":
        assert response_pair(response) == (409, "invalid_transition")
        assert response.data == {"detail": "Only draft QR print batches can be modified.", "code": "invalid_transition"}
        assert snapshot(authenticated_read=True) == before
        assert AuditLog.objects.count() == audits
        return
    expected_status = 201 if route.method == "POST" else 200
    assert response_pair(response) == (expected_status, None)
    if owner == "QrPrintBatchDownloadView":
        assert response["Content-Type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            assert archive.namelist() == ["01-retained-\u03c9.svg"]
            assert "Retained \u03a9" in archive.read(archive.namelist()[0]).decode()
    elif owner == "QrPrintBatchDetailView":
        assert (response.data["id"], response.data["status"]) == (batch.pk, state)
        assert [(r["id"], r["qr_code"]["id"]) for r in response.data["items"]] == [(item.pk, qr.pk)]
    elif owner == "QrPrintBatchListCreateView":
        if route.method == "GET":
            assert (response.data["count"], [r["id"] for r in response.data["results"]]) == (1, [batch.pk])
        else:
            saved = QrPrintBatch.objects.get(pk=response.data["id"])
            assert (saved.title, saved.status, saved.makerspace_id) == (body["title"], "draft", space.pk)
    elif owner == "QrPrintBatchItemView":
        assert response.data == {"id": item.pk}
        item.refresh_from_db()
        assert item.label_text == body["label_text"]
        assert batch.items.count() == 1
    elif owner == "AssetGenerateView":
        assert ([r["id"] for r in response.data["assets"]], response.data["print_batch_id"]) == ([asset.pk], batch.pk)
        assert batch.items.count() == 2
        asset.product.refresh_from_db()
        assert (asset.product.total_quantity, asset.product.available_quantity) == (1, 1)
    else:
        assert owner == "AssetQrView"
        assert (response.data["target_type"], response.data["target_id"]) == ("asset", asset.pk)
    expected_actions = ({"AssetGenerateView": ["asset_units.generated"], "AssetQrView": ["qr.asset_created"],
                        "QrPrintBatchItemView": ["qr_print_batch.item_saved"]}.get(
                            owner, ["qr_print_batch.created"] if route.method == "POST" else []))
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == expected_actions
    if route.method == "GET":
        assert snapshot(authenticated_read=True) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", [r for r in ROUTES if r.view_cls.__name__ == "AssetGenerateView"], ids=lambda r: r.key)
def test_generation_creates_the_missing_unit_and_reconciles_all_buckets(native, route):
    space, client, batch, _item, _qr, asset, _method, _url, body = construct(native, route)
    url = concrete_path(route, space, pk=asset.product_id)
    audits = AuditLog.objects.count()
    response = client.post(url, {**body, "count": 2, "serial_numbers": ["unused-existing", "D10-new"]}, format="json")
    assert response_pair(response) == (201, None)
    units = list(InventoryAsset.objects.filter(product_id=asset.product_id).order_by("pk"))
    assert len(units) == 2
    assert [r["id"] for r in response.data["assets"]] == [r.pk for r in units]
    codes = QrCode.objects.filter(makerspace=space, target_type="asset")
    assert set(codes.values_list("target_id", "status")) == {(unit.pk, "active") for unit in units}
    assert codes.count() == 2
    assert [r["qr"]["id"] for r in response.data["assets"]] == [
        codes.get(target_id=unit.pk).pk for unit in units]
    # serial_numbers addresses newly created rows, not the pre-existing missing-QR unit.
    assert (units[1].serial_number, units[1].status) == ("unused-existing", "available")
    asset.product.refresh_from_db()
    assert (asset.product.total_quantity, asset.product.available_quantity, asset.product.reserved_quantity,
            asset.product.issued_quantity) == (2, 2, 0, 0)
    assert batch.items.count() == 3
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["asset_units.generated"]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_qr_revoke_from_every_live_state_has_exact_effects(native):
    from types import SimpleNamespace
    from django.urls import reverse
    space, actor, client, _product, _target, qr = world(native)
    for state in choices(QrCode):
        with rolled_back():
            QrCode.objects.filter(pk=qr.pk).update(status=state)
            qr.refresh_from_db()
            w = SimpleNamespace(space=space, actor=actor, client=client, objects={"qr": qr})
            case = prepare(w, reverse("qr-revoke", args=[qr.pk]))
            assert case.input_kind == "no_input"
            before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
            response = case.send()
            if state == "revoked":
                assert response_pair(response) == (400, None)
                assert response.data == ["QR code is already revoked."]
                assert [value.code for value in response.data] == ["invalid"]
                assert snapshot(authenticated_read=True) == before
            else:
                assert response_pair(response) == (200, None)
                qr.refresh_from_db()
                assert (qr.status, qr.revoked_at is not None) == ("revoked", True)
                assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["qr.revoked"]
                after = snapshot(authenticated_read=True)
                replay = case.send()
                assert response_pair(replay) == (400, None)
                assert replay.data == ["QR code is already revoked."]
                assert [value.code for value in replay.data] == ["invalid"]
                assert snapshot(authenticated_read=True) == after
