"""Discover bounded serializer fields and both implicit batch/label construction seams."""
import pytest

from apps.inventory.models import InventoryProduct
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from apps.operations.serializers import (
    AssetGenerateSerializer, EmptySerializer, QrPrintBatchCreateSerializer, QrPrintBatchItemCreateSerializer,
)
from tests.inventory.qr_census_support_cx9_wp1r3c import operations, rows
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send
from tests.operations.test_qr_batch_census_cx9_wp1r3c import setup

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
    assert {name for name, method in operations("batch") if method == "POST"} == set(INPUTS)
    assert set(BOUNDS) == {("asset-generate", "count", "min_value", 1),
        ("asset-generate", "count", "max_value", 200),
        ("qr-print-batches", "title", "max_length", 200),
        ("qr-print-batch-items", "label_text", "max_length", 255),
        ("qr-print-batch-items", "sort_order", "min_value", 0)}
    assert QrPrintBatch._meta.get_field("title").max_length == 200
    assert QrPrintBatchItem._meta.get_field("label_text").max_length == 255


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("case", BOUNDS)
def test_each_discovered_bound_accepts_the_boundary_and_refuses_one_step_beyond_without_writes(native, case):
    name, field, kind, maximum = case
    space, client, batch, item, qr, asset, method, url, body = setup(native, (name, "POST"))
    for outside in (True, False):
        value = maximum + (-1 if kind == "min_value" else 1) if outside else maximum
        body[field] = "Ω" * value if kind == "max_length" else value
        before = rows()
        response = send(client, method, url, body)
        assert response_pair(response) == ((400, None) if outside else (201, None))
        if outside:
            assert set(response.data) == {field}
            assert [error.code for error in response.data[field]] == [kind]
            assert rows() == before
        elif name == "asset-generate":
            assert len(response.data["assets"]) == value
            assert batch.items.count() == value + 1
        elif name == "qr-print-batches":
            assert QrPrintBatch.objects.get(pk=response.data["id"]).title == body[field]
        else:
            item.refresh_from_db()
            assert getattr(item, field) == body[field]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("seam", ["generated_title", "generated_caption", "implicit_asset_caption"])
def test_every_implicit_title_or_caption_writer_checks_the_final_composed_text_before_persistence(native, seam):
    operation = ("qr-print-batch-items", "POST") if seam == "implicit_asset_caption" else ("asset-generate", "POST")
    space, client, batch, item, qr, asset, method, url, body = setup(native, operation)
    if seam == "generated_title":
        InventoryProduct.objects.filter(pk=asset.product_id).update(name="Ω" * 200)
        body = {"count": 1, "create_print_batch": True}
        field = "title"
    elif seam == "generated_caption":
        body["name_prefix"] = "Ω" * 255
        field = "label_text"
    else:
        from apps.boxes.models import QrCode
        InventoryProduct.objects.filter(pk=asset.product_id).update(name="Ω" * 200)
        asset.asset_tag = "Ω" * 100
        asset.save(update_fields=["asset_tag"])
        unit_qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        body = {"qr_code_id": unit_qr.pk}
        field = "label_text"
    client.raise_request_exception = False
    before = rows()
    response = send(client, method, url, body)
    assert response_pair(response) == (400, None)
    assert set(response.data) == {field}
    assert [error.code for error in response.data[field]] == ["max_length"]
    assert rows() == before
