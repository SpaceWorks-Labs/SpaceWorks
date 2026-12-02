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
def test_final_print_text_accepts_exact_boundary_and_refuses_one_more(native, outside, seam):
    operation = ("qr-print-batch-items", "POST") if seam == "implicit_unit" else ("asset-generate", "POST")
    space, client, batch, _, _, asset, method, url, body = setup(native, operation)
    if seam == "title":
        name = "\u03a9" * (200 - len(" unit QR labels") + outside)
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
    else:
        suffix = " " + asset.asset_tag if seam == "existing_unit" else " 2"
        if seam == "new_unit":
            QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        prefix = "\u03a9" * (255 - len(suffix) + outside)
        body["name_prefix"] = prefix
        field, expected = "label_text", prefix + suffix
    assert len(expected) == (200 if field == "title" else 255) + outside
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
