"""Composed print identity text has exact persisted bounds, without truncation."""
import pytest

from apps.boxes.models import QrCode
from apps.inventory.models import InventoryProduct
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from tests.inventory.qr_census_support_cx9_wp1r3c import rows
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send
from tests.operations.test_qr_batch_census_cx9_wp1r3c import setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches, pytest.mark.area_asset_units]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("outside", [False, True])
@pytest.mark.parametrize("seam", ["title", "existing_unit", "new_unit", "implicit_unit"])
def test_final_print_text_accepts_exact_boundary_and_refuses_one_more(native, outside, seam, monkeypatch):
    operation = ("qr-print-batch-items", "POST") if seam == "implicit_unit" else ("asset-generate", "POST")
    space, client, batch, _, _, asset, method, url, body = setup(native, operation)
    limit = 200 if seam == "title" else 255
    if seam == "title":
        name = "\u03a9" * (limit - len(" unit QR labels") + outside)
        InventoryProduct.objects.filter(pk=asset.product_id).update(name=name)
        body = {"count": 1, "create_print_batch": True}
        field, expected = "title", name + " unit QR labels"
    elif seam == "implicit_unit":
        name, tag = "\u03a9" * 200, "U" * (52 + outside)
        InventoryProduct.objects.filter(pk=asset.product_id).update(name=name)
        asset.asset_tag = tag
        asset.save(update_fields=["asset_tag"])
        qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        body = {"qr_code_id": qr.pk}
        field, expected = "label_text", name + " - " + tag
    elif seam == "existing_unit":
        name, tag = "\u03a9" * 200, "U" * (54 + outside)
        InventoryProduct.objects.filter(pk=asset.product_id).update(name=name)
        asset.asset_tag = tag
        asset.save(update_fields=["asset_tag"])
        field, expected = "label_text", name + " " + tag
    else:
        QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        # A valid product name plus an ordinal cannot reach 255. Exercise the
        # new-unit guard at a limit that the API can reach with valid inputs.
        limit = 201
        monkeypatch.setattr(QrPrintBatchItem._meta.get_field("label_text"), "max_length", limit)
        name = "\u03a9" * (limit - len(" 2") + outside)
        InventoryProduct.objects.filter(pk=asset.product_id).update(name=name)
        field, expected = "label_text", name + " 2"
    assert len(expected) == limit + outside
    before = rows()
    if outside:
        with no_domain_writes():
            response = send(client, method, url, body)
        assert response_pair(response) == (400, None)
        assert set(response.data) == {field}
        assert [error.code for error in response.data[field]] == ["max_length"]
        assert rows() == before
    else:
        response = send(client, method, url, body)
        assert response_pair(response) == (201, None)
        if field == "title":
            assert QrPrintBatch.objects.get(pk=response.data["print_batch_id"]).title == expected
        else:
            assert QrPrintBatchItem.objects.filter(batch=batch, label_text=expected).count() == 1
