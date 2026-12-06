"""QR batch transitions and the transfer service's single-step/history contract."""
import pytest
from django.urls import reverse
from rest_framework.exceptions import APIException

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.inventory.models import InventoryProduct
from apps.operations.models import InventoryAdjustment, QrPrintBatch, QrPrintBatchItem, StockTransfer
from apps.operations.services_qr_assets import add_qr_to_batch, mark_batch_printed
from apps.operations.services_transfers import apply_stock_transfer
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches, pytest.mark.area_stock_transfers,
              pytest.mark.area_inventory]
DEFECTS = {
    "add_qr_to_batch": "CENSUS-D10-4: Frozen QR batch mutation raises an untyped validation array",
    "mark_batch_printed": "CENSUS-D10-4: Non-draft QR printing raises an untyped validation array",
}


@pytest.fixture
def operations_world(db):
    return object_world(False)


def parameters():
    for operation in DEFECTS:
        for status in choices(QrPrintBatch):
            yield pytest.param(operation, status, id=operation + "-" + status)


@pytest.mark.parametrize("operation,status", list(parameters()))
def test_batch_command_from_every_choice(operations_world, operation, status):
    space, _client, objects = operations_world
    actor = objects["stocktake"].started_by
    batch = QrPrintBatch.objects.create(makerspace=space, title="D10 batch", status=status)
    box = objects["box"]
    qr, _created = QrCode.objects.get_or_create(makerspace=space, target_type="box", target_id=box.pk,
                                               status="active", defaults={"created_by": actor})
    before, audits = snapshot(), AuditLog.objects.count()
    def call():
        if operation == "add_qr_to_batch":
            return add_qr_to_batch(batch, qr, label_text="D10 label", sort_order=0)
        return mark_batch_printed(actor, batch)
    if status != "draft":
        with pytest.raises(APIException) as failure:
            call()
        assert snapshot() == before
        assert AuditLog.objects.count() == audits
        assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
        return
    result = call()
    batch.refresh_from_db()
    if operation == "mark_batch_printed":
        assert (result.pk, batch.status) == (batch.pk, "printed")
        assert batch.printed_at is not None
        assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["qr_print_batch.printed"]
    else:
        assert (result.batch_id, result.qr_code_id, result.label_text, result.sort_order, batch.status) == (
            batch.pk, qr.pk, "D10 label", 0, "draft")
        assert QrPrintBatchItem.objects.filter(batch=batch).count() == 1
        assert AuditLog.objects.count() == audits
        after = snapshot()
        assert call().pk == result.pk
        assert snapshot() == after


def test_transfer_service_creates_applied_stock_and_preserves_all_history_states(operations_world):
    space, client, objects = operations_world
    actor, source = objects["stocktake"].started_by, objects["box"]
    product = make_product(space, name="D10 transferred stock")
    product.box = source
    product.save(update_fields=["box"])
    audits, count = AuditLog.objects.count(), StockTransfer.objects.count()
    transfer = apply_stock_transfer(actor, space, {"source_container_id": source.pk,
        "destination_container_id": None, "reason": "D10 transfer", "lines": [{"product_id": product.pk, "quantity": 2}]})
    product.refresh_from_db()
    destination = InventoryProduct.objects.get(makerspace=space, name=product.name, box=None)
    assert (transfer.status, transfer.source_makerspace_id, transfer.destination_makerspace_id) == (
        "applied", space.pk, space.pk)
    assert (product.available_quantity, destination.available_quantity) == (8, 2)
    assert StockTransfer.objects.count() == count + 1
    assert list(transfer.lines.values_list("product_id", "quantity")) == [(product.pk, 2)]
    assert InventoryAdjustment.objects.filter(transfer=transfer).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["stock_transfer.applied"]
    for status in choices(StockTransfer):
        with rolled_back():
            StockTransfer.objects.filter(pk=transfer.pk).update(status=status)
            before = snapshot()
            response = client.get(reverse("stock-transfer-detail", args=[transfer.pk]))
            assert response_pair(response) == (200, None)
            assert (response.data["id"], response.data["status"]) == (transfer.pk, status)
            assert snapshot() == before
