"""Resolver-driven batch verbs, frozen states, rendered identities and field bounds."""
import io
import zipfile

import pytest
from django.urls import reverse

from apps.inventory.models import InventoryAsset
from apps.operations.models import QrPrintBatch
from apps.operations.services_qr_assets import add_qr_to_batch
from tests.inventory.qr_census_support_cx9_wp1r3c import (
    BATCH_CASES, actions, audit_cursor, operations, rows, world,
)
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches]
OPS = operations("batch")


def setup(native, operation):
    space, actor, client, product, target, qr = world(native)
    target.tracking_mode = "individual"
    target.total_quantity = target.available_quantity = 1
    target.save(update_fields=["tracking_mode", "total_quantity", "available_quantity"])
    asset = InventoryAsset.objects.create(makerspace=space, product=target, asset_tag="UNIT-1")
    batch = QrPrintBatch.objects.create(makerspace=space, title="Retained Ω", created_by=actor)
    item = add_qr_to_batch(batch, qr, "Retained Ω")
    name, method = operation
    body, kwargs = {}, {"pk": batch.pk}
    if name == "qr-print-batches":
        kwargs, body = {"makerspace_id": space.pk}, {"title": "New Ω"}
    elif name == "qr-print-batch-items":
        body = {"qr_code_id": qr.pk, "label_text": "Changed Ω"}
    elif name == "qr-print-batch-items-bulk":
        body = {"product_ids": [make_product(space, name="Bulk item").pk]}
    elif name == "asset-generate":
        kwargs, body = {"pk": target.pk}, {"count": 1, "print_batch_id": batch.pk}
    elif name == "asset-qr":
        kwargs = {"pk": asset.pk}
    return space, client, batch, item, qr, asset, method, reverse(name, kwargs=kwargs), body


def test_batch_resolver_and_state_census_cannot_silently_gain_an_uncovered_operation():
    assert set(OPS) == BATCH_CASES
    assert set(QrPrintBatch.Status.values) == {"draft", "printed", "archived"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
@pytest.mark.parametrize("state", QrPrintBatch.Status.values)
def test_all_batch_consumers_have_exact_effects_in_every_saved_state(native, operation, state):
    space, client, batch, item, qr, asset, method, url, body = setup(native, operation)
    QrPrintBatch.objects.filter(pk=batch.pk).update(status=state)
    name = operation[0]
    before, cursor = rows(), audit_cursor()
    response = send(client, method, url, body)
    frozen_writer = name in {"qr-print-batch-items", "qr-print-batch-items-bulk", "asset-generate"} and state != "draft"
    if frozen_writer:
        # Wave D, CENSUS-D10-4 applies to every batch consumer.
        assert response_pair(response) == (409, "invalid_transition")
        assert response.data == {"detail": "Only draft QR print batches can be modified.", "code": "invalid_transition"}
        assert rows() == before
        return
    status = 201 if method == "POST" else 200
    assert response_pair(response) == (status, None)
    expected_audit = {"asset-generate": ["asset_units.generated"], "asset-qr": ["qr.asset_created"],
        "qr-print-batch-items": ["qr_print_batch.item_saved"],
        "qr-print-batch-items-bulk": ["qr.tool_created", "qr_print_batch.item_saved"]}
    assert actions(cursor) == (expected_audit.get(name, ["qr_print_batch.created"] if method == "POST" else []))
    if name == "qr-print-batch-download":
        assert response["Content-Type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            assert archive.namelist() == ["01-retained-ω.svg"]
            assert "Retained Ω" in archive.read(archive.namelist()[0]).decode()
    elif name == "qr-print-batch-detail":
        assert (response.data["id"], response.data["status"]) == (batch.pk, state)
        assert [(row["id"], row["qr_code"]["id"], row["label_text"]) for row in response.data["items"]] == [
            (item.pk, qr.pk, "Retained Ω")]
    elif name == "qr-print-batches":
        if method == "GET":
            assert [row["id"] for row in response.data["results"]] == [batch.pk]
        else:
            assert QrPrintBatch.objects.get(pk=response.data["id"]).title == "New Ω"
    elif name == "qr-print-batch-items":
        assert response.data == {"id": item.pk}
        item.refresh_from_db()
        assert item.label_text == "Changed Ω"
    elif name == "qr-print-batch-items-bulk":
        assert response.data == {"added": 1, "skipped": []}
        assert batch.items.count() == 2
    elif name == "asset-generate":
        assert ([row["id"] for row in response.data["assets"]], response.data["print_batch_id"]) == ([asset.pk], batch.pk)
        assert batch.items.count() == 2
    else:
        assert (response.data["target_type"], response.data["target_id"]) == ("asset", asset.pk)
    if method == "GET":
        assert rows() == before
    assert rows()["boxes.QrScanEvent"] == before["boxes.QrScanEvent"]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPS)
def test_all_batch_operations_reject_unadvertised_methods_without_effects(native, operation):
    space, client, batch, item, qr, asset, _, url, body = setup(native, operation)
    allowed = {method for name, method in OPS if name == operation[0]}
    for method in sorted({"GET", "POST", "PUT", "PATCH", "DELETE"} - allowed):
        before = rows()
        response = send(client, method, url, body)
        assert response_pair(response) == (405, "method_not_allowed")
        assert response.data == {"detail": f'Method "{method}" not allowed.', "code": "method_not_allowed"}
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("status", ["active", "revoked"])
def test_batch_rendering_repeats_a_live_label_and_leaves_a_revoked_one_out(native, status):
    space, client, batch, item, qr, asset, _, url, body = setup(native, ("qr-print-batch-download", "GET"))
    qr.status = status
    qr.save(update_fields=["status"])
    before = rows()
    downloads = []
    for _ in range(2):
        response = send(client, "GET", url)
        assert response_pair(response) == (200, None)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            downloads.append({entry: archive.read(entry) for entry in archive.namelist()})
    assert downloads[0] == downloads[1]
    assert len(downloads[0]) == (1 if status == "active" else 0)  # a revoked label is never printed again
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
def test_missing_qr_item_reference_is_exact_not_found_and_keeps_all_rows(native):
    space, client, batch, item, qr, asset, method, url, body = setup(native, ("qr-print-batch-items", "POST"))
    before = rows()
    response = send(client, method, url, {**body, "qr_code_id": 99999999})
    assert response_pair(response) == (404, "not_found")
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("destination", ["existing", "new"])
def test_every_generated_batch_destination_is_refused_off_then_restored_with_same_body(native, destination):
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    space, client, batch, item, qr, asset, method, url, body = setup(native, ("asset-generate", "POST"))
    if destination == "new":
        body.pop("print_batch_id")
        body["create_print_batch"] = True
    original = switch(space, "qr_print_batches")
    before = rows()
    response = send(client, method, url, body)
    assert response_pair(response) == (404, "module_disabled")
    assert response.data["module"] == "qr_print_batches"
    assert rows() == before
    switch(space, "qr_print_batches", original=original)
    restored = send(client, method, url, body)
    assert response_pair(restored) == (201, None)
    stored = QrPrintBatch.objects.get(pk=restored.data["print_batch_id"])
    assert stored.items.filter(qr_code__target_id=asset.pk).count() == 1


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("foreign", [False, True])
def test_every_generated_batch_reference_conceals_missing_and_foreign_ids_without_partial_assets(native, foreign):
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    space, client, batch, item, qr, asset, method, url, body = setup(native, ("asset-generate", "POST"))
    body["print_batch_id"] = QrPrintBatch.objects.create(
        makerspace=live_space("r3c-foreign-batch", MODULE_KEYS), title="Foreign").pk if foreign else 99999999
    before = rows()
    client.raise_request_exception = False
    response = send(client, method, url, body)
    assert response_pair(response) == (404, "not_found")
    assert rows() == before
