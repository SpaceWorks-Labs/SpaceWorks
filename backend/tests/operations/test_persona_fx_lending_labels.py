"""persona-fx-lending F2 and F6: container labels in print batches, and many items in one call."""
import io
import zipfile

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode
from apps.inventory.models import TrackingMode
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import object_world
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_qr_print_batches,
              pytest.mark.area_qr_management]


def _box_qr(space, label):
    box = Box.objects.create(makerspace=space, label=label)
    return QrCode.objects.get_or_create(makerspace=space, target_type=QrCode.TargetType.BOX, target_id=box.pk,
                                        status=QrCode.Status.ACTIVE)[0]


def test_container_qr_joins_a_batch_and_prints_in_the_zip():
    space, client, objects = object_world(False)
    batch = objects["batch"]
    qr = _box_qr(space, "Red bin")
    response = client.post(reverse("qr-print-batch-items", args=[batch.pk]), {"qr_code_id": qr.pk}, format="json")
    assert response.status_code == 201, response.content  # 400 before F2
    item = batch.items.get()
    assert (item.target_type, item.label_text) == ("box", "Red bin")
    download = client.get(reverse("qr-print-batch-download", args=[batch.pk]))
    names = zipfile.ZipFile(io.BytesIO(download.content)).namelist()
    assert names == ["01-red-bin.svg"]


def test_container_qr_from_another_space_is_refused():
    space, client, objects = object_world(False)
    other = live_space("fx-lending-other-space", MODULE_KEYS)
    qr = _box_qr(other, "Foreign bin")
    response = client.post(reverse("qr-print-batch-items", args=[objects["batch"].pk]), {"qr_code_id": qr.pk}, format="json")
    assert response.status_code == 404
    assert not objects["batch"].items.exists()


def test_member_card_qr_is_still_refused():
    space, client, objects = object_world(False)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.MEMBER_CARD, target_id=1)
    response = client.post(reverse("qr-print-batch-items", args=[objects["batch"].pk]), {"qr_code_id": qr.pk}, format="json")
    assert response.status_code == 400


def test_thirty_selected_items_join_a_batch_in_one_call():
    space, client, objects = object_world(False)
    batch = objects["batch"]
    products = [make_product(space, name=f"Bulk item {index}") for index in range(30)]
    unit = make_product(space, name="Unit tracked", tracking_mode=TrackingMode.INDIVIDUAL,
                        total_quantity=0, available_quantity=0)
    response = client.post(reverse("qr-print-batch-items-bulk", args=[batch.pk]),
                           {"product_ids": [product.pk for product in products] + [unit.pk]}, format="json")
    assert response.status_code == 201, response.content
    assert response.data == {"added": 30, "skipped": [{"product_id": unit.pk, "code": "individual_tracking"}]}
    assert batch.items.count() == 30
    assert AuditLog.objects.filter(action="qr_print_batch.item_saved", target_id=str(batch.pk)).exists()


def test_bulk_refuses_an_item_from_another_space_without_partial_writes():
    space, client, objects = object_world(False)
    other = live_space("fx-lending-bulk-other", MODULE_KEYS)
    mine, foreign = make_product(space, name="Mine"), make_product(other, name="Foreign")
    response = client.post(reverse("qr-print-batch-items-bulk", args=[objects["batch"].pk]),
                           {"product_ids": [mine.pk, foreign.pk]}, format="json")
    assert response.status_code == 404
    assert not objects["batch"].items.exists()
