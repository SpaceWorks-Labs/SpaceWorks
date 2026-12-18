"""FLOW-LEND (decision 1139): unit QR creation x every unit status, and scanning a revoked label."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode, QrScanEvent
from apps.inventory.models import InventoryAsset
from tests.inventory.test_flow_lend_core import buckets
from tests.inventory.test_tracking_conversion_invflows import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_qr_management]


@pytest.mark.parametrize("status", InventoryAsset.Status.values)
def test_creating_a_unit_qr_is_idempotent_audited_once_and_never_moves_the_unit_or_a_bucket(status):
    space, _, client, product = world(False, slug=f"flend-aqr-{status}", tracking_mode="individual", total_quantity=1, available_quantity=1)
    unit = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"aqr-{status}", status=status)
    before = buckets(product)
    url = reverse("asset-qr", args=[unit.pk])
    first = client.post(url, {}, format="json")
    again = client.post(url, {}, format="json")
    if status == InventoryAsset.Status.RETIRED:
        for response in (first, again):
            assert (response.status_code, response.json()["code"]) == (400, "asset_retired")
        assert not QrCode.objects.filter(target_type="asset", target_id=unit.pk).exists()
        assert not AuditLog.objects.filter(action="qr.asset_created", makerspace=space).exists()
        unit.refresh_from_db()
        assert unit.status == status and buckets(product) == before
        return
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.data["id"] == again.data["id"]
    assert QrCode.objects.filter(target_type="asset", target_id=unit.pk, status="active").count() == 1
    assert AuditLog.objects.filter(action="qr.asset_created", target_id=str(first.data["id"])).count() == 1
    unit.refresh_from_db()
    assert unit.status == status and buckets(product) == before


def test_scanning_a_revoked_label_is_a_404_and_records_no_scan():
    space, _, client, product = world(False, slug="flend-scan-revoked")
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk,
                               status="revoked", revoked_at=timezone.now())
    response = client.post(reverse("qr-scan"), {"payload": qr.payload, "context": "inventory_check"}, format="json")
    assert response.status_code == 404 and response.data["code"] == "not_found", response.content
    assert not QrScanEvent.objects.filter(qr_code=qr).exists()
