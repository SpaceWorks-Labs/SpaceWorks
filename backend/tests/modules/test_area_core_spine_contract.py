"""Optional switches retain real completed handovers and keep core readers usable.

One ordinary loan per case, using the existing evidence/QR workflow fixture. This
proves core domain history, not each optional module's own records or routes.
"""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, ReturnEvent
from apps.inventory.models import InventoryProduct
from apps.makerspaces.guards import SurfaceOff, require_module
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_install import install_module, uninstall_module
from apps.makerspaces.module_registry import MODULE_KEYS, core_module_keys, with_dependencies
from tests.makerspaces.test_core_module_independence import _client, run_loan_spine


@pytest.mark.django_db
@pytest.mark.parametrize("module_key", sorted(MODULE_KEYS - core_module_keys()))
def test_optional_switch_retains_completed_core_handover_and_restores_core_readers(module_key, monkeypatch):
    # The helper submits, accepts, scans the box, issues and returns with distinct
    # photos and remarks through the API; only storage finalization is stubbed.
    slug = f"area-core-{module_key.replace('_', '-')}"
    run_loan_spine(slug, sorted(core_module_keys()), monkeypatch)
    space = Makerspace.objects.get(slug=slug)
    loan = HardwareRequest.objects.get(makerspace=space)
    product = InventoryProduct.objects.get(makerspace=space)
    staff = _client(loan.issued_by)
    assert loan.status == HardwareRequest.Status.RETURNED
    assert list(loan.items.values_list("issued_quantity", "returned_quantity")) == [(1, 1)]
    assert list(BoxScan.objects.filter(request=loan).order_by("pk").values_list("context", flat=True)) == [
        BoxScan.Context.ISSUE, BoxScan.Context.RETURN,
    ]
    returned = ReturnEvent.objects.get(request=loan)
    assert returned.remark == "Returned complete and inspected."
    assert list(EvidencePhoto.objects.filter(makerspace=space).order_by("pk").values_list(
        "evidence_type", "consumption_state",
    )) == [("issue", "consumed"), ("return", "consumed")]

    created = staff.post("/api/v1/admin/qr/tools", {
        "makerspace_id": space.pk, "product_id": product.pk,
    }, format="json")
    assert created.status_code == 201
    qr = QrCode.objects.get(makerspace=space, target_id=product.pk, target_type=QrCode.TargetType.PRODUCT)
    assert created.data["id"] == qr.pk

    def read_core():
        catalogue = _client().get(reverse("inventory:public-inventory", args=[space.slug]))
        assert catalogue.status_code == 200
        assert catalogue.data["count"] == 1
        assert [row["id"] for row in catalogue.data["results"]] == [product.pk]
        history = staff.get(reverse("hardware_requests:request-history", args=[space.pk]))
        assert history.status_code == 200
        assert history.data["count"] == 1
        assert [(row["id"], row["status"]) for row in history.data["results"]] == [(loan.pk, "returned")]
        status = _client().get(reverse("hardware_requests:request-status", args=[loan.public_token]))
        assert status.status_code == 200
        assert status.data["status"] == "returned"
        resolved = staff.post("/api/v1/admin/qr/resolve", {"payload": qr.payload}, format="json")
        assert resolved.status_code == 200
        assert resolved.data["qr"]["id"] == qr.pk
        assert (resolved.data["target"]["type"], resolved.data["target"]["id"]) == ("product", product.pk)
        return catalogue.data, history.data, status.data, resolved.data["qr"], resolved.data["target"]

    assert install_module(space, module_key) == sorted(with_dependencies({module_key}) - core_module_keys())
    assert require_module(space, module_key) is space
    on_payloads = read_core()
    rows = [
        User.objects.filter(pk=loan.issued_by_id),
        InventoryProduct.objects.filter(pk=product.pk),
        HardwareRequest.objects.filter(pk=loan.pk),
        HardwareRequestItem.objects.filter(request=loan),
        Box.objects.filter(makerspace=space), BoxScan.objects.filter(request=loan),
        EvidencePhoto.objects.filter(makerspace=space), ReturnEvent.objects.filter(request=loan),
        QrCode.objects.filter(pk=qr.pk), QrScanEvent.objects.filter(makerspace=space),
        AuditLog.objects.filter(makerspace=space),
    ]
    # Freeze the IDs as well as the full rows: later scanner reads append events,
    # while every original event/photo/remark/audit row must remain byte-for-byte.
    frozen = [(query.model, list(query.values_list("pk", flat=True)), list(query.order_by("pk").values()))
              for query in rows]
    before_audit_ids = list(AuditLog.objects.filter(makerspace=space).values_list("pk", flat=True))
    assert uninstall_module(space, module_key) == [module_key]
    with pytest.raises(SurfaceOff) as caught:
        require_module(space, module_key)
    assert caught.value.status_code == 404
    assert str(caught.value.detail["code"]) == "module_disabled"
    assert str(caught.value.detail["module"]) == module_key
    assert read_core() == on_payloads
    for model, ids, before in frozen:
        assert list(model.objects.filter(pk__in=ids).order_by("pk").values()) == before

    assert install_module(space, module_key) == [module_key]
    assert require_module(space, module_key) is space
    assert read_core() == on_payloads
    for model, ids, before in frozen:
        assert list(model.objects.filter(pk__in=ids).order_by("pk").values()) == before
    assert list(QrScanEvent.objects.filter(makerspace=space).order_by("pk").values_list("context", flat=True)) == [
        QrScanEvent.Context.SCANNER_LOOKUP,
        QrScanEvent.Context.SCANNER_LOOKUP,
        QrScanEvent.Context.SCANNER_LOOKUP,
    ]
    assert list(AuditLog.objects.filter(makerspace=space).exclude(pk__in=before_audit_ids)
                .order_by("pk").values_list("action", flat=True)) == [
        # Each scanner-lookup read records its immutable scan together with a qr.scanned audit entry.
        "makerspace.capabilities_changed", "qr.scanned", "makerspace.capabilities_changed", "qr.scanned",
    ]
