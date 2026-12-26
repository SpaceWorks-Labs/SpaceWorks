"""Discover bounded serializer fields and both implicit batch/label construction seams."""
import pytest

from apps.boxes.models import QrCode
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from apps.operations.serializers import (
    AssetGenerateSerializer, EmptySerializer, QrPrintBatchCreateSerializer, QrPrintBatchItemCreateSerializer,
)
from apps.operations.views_qr_batch_bulk import MAX_BULK_ITEMS, QrPrintBatchBulkItemsSerializer
from tests.inventory.qr_census_support_cx9_wp1r3c import operations, rows
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send
from tests.operations.test_qr_batch_census_cx9_wp1r3c import setup
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches]
INPUTS = {
    "asset-generate": AssetGenerateSerializer, "asset-qr": EmptySerializer,
    "qr-print-batches": QrPrintBatchCreateSerializer,
    "qr-print-batch-items": QrPrintBatchItemCreateSerializer,
}
BOUNDS = tuple((name, field_name, kind, value) for name, cls in INPUTS.items()
    for field_name, field in cls().fields.items()
    for kind in ("min_value", "max_value", "max_length")
    if (value := getattr(field, kind, None)) is not None)


def test_every_batch_writer_and_bounded_field_is_in_the_input_census():
    # The bulk route takes a list, so its bounds are read off the serializer below.
    assert {name for name, method in operations("batch") if method == "POST"} == {*INPUTS, "qr-print-batch-items-bulk"}
    assert set(BOUNDS) == {
        ("asset-generate", "count", "min_value", 1),
        ("asset-generate", "count", "max_value", 200),
        ("asset-generate", "name_prefix", "max_length", 100),
        ("asset-generate", "serial_numbers", "max_length", 200),
        ("asset-generate", "print_batch_id", "min_value", 1),
        ("asset-generate", "print_batch_id", "max_value", 9223372036854775807),
        ("qr-print-batches", "title", "max_length", 200),
        ("qr-print-batch-items", "qr_code_id", "min_value", 1),
        ("qr-print-batch-items", "qr_code_id", "max_value", 9223372036854775807),
        ("qr-print-batch-items", "label_text", "max_length", 255),
        ("qr-print-batch-items", "sort_order", "min_value", 0),
        ("qr-print-batch-items", "sort_order", "max_value", 2147483647),
    }
    assert QrPrintBatch._meta.get_field("title").max_length == 200
    assert QrPrintBatchItem._meta.get_field("label_text").max_length == 255


@pytest.mark.parametrize(("ids", "accepted"), [
    ([1], True), ([9223372036854775807], True), (list(range(1, MAX_BULK_ITEMS + 1)), True),
    ([], False), ([0], False), ([9223372036854775808], False), (list(range(1, MAX_BULK_ITEMS + 2)), False),
])
def test_the_bulk_item_list_is_bounded(ids, accepted):
    assert QrPrintBatchBulkItemsSerializer(data={"product_ids": ids}).is_valid() is accepted


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("case", BOUNDS)
def test_each_discovered_bound_accepts_the_boundary_and_refuses_one_step_beyond_without_writes(native, case):
    name, field, kind, boundary = case
    space, client, batch, _, qr, asset, method, url, body = setup(native, (name, "POST"))
    if field == "print_batch_id" and batch.pk != boundary:
        batch = QrPrintBatch.objects.create(
            pk=boundary, makerspace=space, title="Boundary batch", created_by_id=batch.created_by_id,
        )
    if field == "qr_code_id" and qr.pk != boundary:
        qr = QrCode.objects.create(pk=boundary, makerspace=space, target_type="asset", target_id=asset.pk)
    if field == "serial_numbers":
        # Give the existing unit its QR so generation creates a new row for every serial.
        QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        body["count"] = boundary
        valid = [f"SN-{index}" for index in range(boundary)]
        invalid = [*valid, "SN-extra"]
    elif kind == "max_length":
        valid, invalid = "Ω" * boundary, "Ω" * (boundary + 1)
    else:
        valid, invalid = boundary, boundary + (-1 if kind == "min_value" else 1)

    initial_items = batch.items.count()
    before = rows()
    with no_domain_writes():
        refused = send(client, method, url, {**body, field: invalid})
    assert response_pair(refused) == (400, None)
    assert set(refused.data) == {field}
    assert [error.code for error in refused.data[field]] == [kind]
    assert rows() == before

    body[field] = valid
    response = send(client, method, url, body)
    assert response_pair(response) == (201, None)
    if name == "asset-generate":
        generated = response.data["assets"]
        assert len(generated) == body["count"]
        assert response.data["print_batch_id"] == batch.pk
        assert batch.items.count() == initial_items + body["count"]
        if field == "name_prefix":
            caption = batch.items.get(qr_code_id=generated[0]["qr"]["id"]).label_text
            assert caption == f"{valid} {asset.asset_tag}"
        elif field == "serial_numbers":
            ids = [unit["id"] for unit in generated]
            stored = InventoryAsset.objects.in_bulk(ids)
            assert [stored[unit_id].serial_number for unit_id in ids] == valid
    elif name == "qr-print-batches":
        assert QrPrintBatch.objects.get(pk=response.data["id"]).title == body[field]
    else:
        item = batch.items.get(qr_code=qr)
        assert response.data == {"id": item.pk}
        assert getattr(item, field) == body[field]


@pytest.mark.parametrize("native", [False, True])
def test_asset_generate_bounds_each_serial_number_without_writes_on_refusal(native):
    space, client, _, _, _, asset, method, url, body = setup(native, ("asset-generate", "POST"))
    # Give the existing unit a QR so the request creates a new unit with the supplied serial.
    QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
    serial = "Ω" * 100
    before = rows()
    with no_domain_writes():
        refused = send(client, method, url, {**body, "serial_numbers": [serial + "Ω"]})
    assert response_pair(refused) == (400, None)
    assert set(refused.data) == {"serial_numbers"}
    errors = refused.data["serial_numbers"]
    assert set(errors) == {0}
    assert [error.code for error in errors[0]] == ["max_length"]
    assert rows() == before

    response = send(client, method, url, {**body, "serial_numbers": [serial]})
    assert response_pair(response) == (201, None)
    (generated,) = response.data["assets"]
    assert InventoryAsset.objects.get(pk=generated["id"]).serial_number == serial


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize(("name", "field"), [
    ("asset-generate", "print_batch_id"),
    ("qr-print-batch-items", "qr_code_id"),
])
def test_batch_writer_id_conceals_foreign_and_missing_rows(native, name, field):
    _, client, _, _, _, _, method, url, body = setup(native, (name, "POST"))
    foreign = live_space("r3c-foreign-bound-id", MODULE_KEYS)
    if field == "print_batch_id":
        foreign_row = QrPrintBatch.objects.create(makerspace=foreign, title="Foreign batch")
    else:
        product = make_product(foreign)
        foreign_row = QrCode.objects.create(makerspace=foreign, target_type="product", target_id=product.pk)
    missing_id = 9223372036854775807
    assert not type(foreign_row).objects.filter(pk=missing_id).exists()
    before = rows()
    with no_domain_writes():
        missing = send(client, method, url, {**body, field: missing_id})
        concealed = send(client, method, url, {**body, field: foreign_row.pk})
    assert response_pair(missing) == response_pair(concealed) == (404, "not_found")
    assert missing.content == concealed.content
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("seam", ["generated_title", "generated_caption", "implicit_asset_caption"])
def test_every_implicit_title_or_caption_writer_checks_the_final_composed_text_before_persistence(native, seam):
    operation = ("qr-print-batch-items", "POST") if seam == "implicit_asset_caption" else ("asset-generate", "POST")
    space, client, _, _, _, asset, method, url, body = setup(native, operation)
    if seam == "generated_title":
        InventoryProduct.objects.filter(pk=asset.product_id).update(name="Ω" * 200)
        body = {"count": 1, "create_print_batch": True}
        field = "title"
    elif seam == "generated_caption":
        InventoryProduct.objects.filter(pk=asset.product_id).update(name="Ω" * 200)
        asset.asset_tag = "Ω" * 55
        asset.save(update_fields=["asset_tag"])
        field = "label_text"
    else:
        InventoryProduct.objects.filter(pk=asset.product_id).update(name="Ω" * 200)
        asset.asset_tag = "Ω" * 100
        asset.save(update_fields=["asset_tag"])
        unit_qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        body = {"qr_code_id": unit_qr.pk}
        field = "label_text"
    client.raise_request_exception = False
    before = rows()
    with no_domain_writes():
        response = send(client, method, url, body)
    assert response_pair(response) == (400, None)
    assert set(response.data) == {field}
    assert [error.code for error in response.data[field]] == ["max_length"]
    assert rows() == before
