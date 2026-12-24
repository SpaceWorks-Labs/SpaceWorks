"""journeys-leads-2 F3: a revoked label in a print batch can be replaced and is never printed."""
import io
import zipfile

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.boxes.models import QrCode
from apps.operations.services_qr_assets import add_qr_to_batch
from tests.modules.switch_matrix_object_helpers import object_world
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_qr_print_batches,
              pytest.mark.area_qr_management]


def _label(space, name):
    product = make_product(space, name=name)
    return product, QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)


def _revoke(qr):
    QrCode.objects.filter(pk=qr.pk).update(status=QrCode.Status.REVOKED, revoked_at=timezone.now())


def test_a_new_code_takes_the_place_of_the_revoked_label():
    space, client, objects = object_world(False)
    batch = objects["batch"]
    product, old = _label(space, "Meter")
    _other, second = _label(space, "Drill")
    first = add_qr_to_batch(batch, old, "Meter A")
    add_qr_to_batch(batch, second)
    _revoke(old)

    detail = client.get(reverse("qr-print-batch-detail", args=[batch.pk])).data
    assert [row["qr_code"] is None for row in detail["items"]] == [True, False]
    zipped = client.get(reverse("qr-print-batch-download", args=[batch.pk])).content
    assert zipfile.ZipFile(io.BytesIO(zipped)).namelist() == ["01-drill.svg"]

    new = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    response = client.post(reverse("qr-print-batch-items", args=[batch.pk]),
                           {"qr_code_id": new.pk, "label_text": "Meter A"}, format="json")
    assert response.status_code == 201 and response.data == {"id": first.pk}
    assert list(batch.items.values_list("qr_code_id", "label_text")) == [(new.pk, "Meter A"), (second.pk, "Drill")]


def test_adding_a_label_again_clears_every_revoked_one_of_the_same_item():
    space, _client, objects = object_world(False)
    batch = objects["batch"]
    product, old = _label(space, "Meter")
    add_qr_to_batch(batch, old)
    _revoke(old)
    new = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    batch.items.create(qr_code=new, label_text="Meter", target_type="product", target_id=product.pk, sort_order=9)
    add_qr_to_batch(batch, new)
    assert list(batch.items.values_list("qr_code_id", flat=True)) == [new.pk]


def test_a_printer_gets_no_empty_job():
    from uuid import uuid4

    from apps.devices.models import LabelPrintCommand
    from apps.devices.services_label_commands import create_label_command
    from tests.devices.helpers_labels import label_case
    case = label_case("revoked-labels", count=1)
    _revoke(case["batch"].items.get().qr_code)
    with pytest.raises(ValidationError, match="Every label in this batch was revoked"):
        create_label_command(case["actor"], case["batch"].pk, device_id=case["device"].pk, request_id=uuid4())
    assert not LabelPrintCommand.objects.filter(batch=case["batch"]).exists()
