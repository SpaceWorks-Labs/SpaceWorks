"""FIX-840: a self-checkout return of a QR asset equals a staff return of the same asset."""
import pytest

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.hardware_requests.direct_loan_returns import return_direct_loan
from apps.hardware_requests.self_checkout_returns import return_tool
from apps.hardware_requests.self_checkout_workflow import checkout_tool
from apps.hardware_requests.workflow_errors import InvalidTransition
from apps.inventory.models import InventoryAsset, TrackingMode
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.return_helpers import make_issue_evidence, make_return_evidence

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_inventory]

COUNTS = ("available_quantity", "issued_quantity", "damaged_quantity", "lost_quantity", "reserved_quantity")


def _world(monkeypatch):
    space, _client, actor, product, issue, _returned = handout_world(False, monkeypatch)
    product.tracking_mode = TrackingMode.INDIVIDUAL
    product.total_quantity = product.available_quantity = 2
    product.save()
    loans = []
    for tag, evidence in (("A-1", issue), ("A-2", make_issue_evidence(space, actor))):
        asset = InventoryAsset.objects.create(
            makerspace=space, product=product, asset_tag=tag, public_self_checkout_enabled=True
        )
        qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
        loans.append((asset, qr, checkout_tool(space, actor, qr.payload, evidence_id=evidence.pk)))
    return space, actor, product, loans


def _state(product, asset):
    product.refresh_from_db()
    asset.refresh_from_db()
    return asset.status, tuple(getattr(product, field) for field in COUNTS)


def test_self_checkout_return_matches_staff_return_of_the_same_kind_of_asset(monkeypatch):
    space, actor, product, loans = _world(monkeypatch)
    (self_asset, self_qr, self_loan), (staff_asset, staff_qr, staff_loan) = loans
    assert _state(product, self_asset)[1][:2] == (0, 2)

    return_tool(space, actor, self_qr.payload, evidence_id=make_return_evidence(space, actor).pk,
                remark="self ok")
    after_self = _state(product, self_asset)
    assert after_self == ("available", (1, 1, 0, 0, 0))

    item = staff_loan.request.items.get()
    return_direct_loan(
        staff_loan, actor, make_return_evidence(space, actor).pk, "staff ok",
        [{"item_id": item.pk, "returned": 1, "damaged": 0, "missing": 0}],
        qr_payload=staff_qr.payload,  # a QR-tracked loan requires its scan on the staff path too
    )
    after_staff = _state(product, staff_asset)
    assert after_staff[0] == after_self[0] == "available"
    assert after_staff[1] == (2, 0, 0, 0, 0)  # one more unit back; per-asset deltas are identical

    self_actions = list(AuditLog.objects.filter(target_id=str(self_loan.request_id)).values_list("action", flat=True))
    assert self_actions.count("public_tool.returned") == 1
    # the staff path logs against the loan row (record_item_logs), not the request, so count by action
    staff_rows = AuditLog.objects.filter(action="admin_direct.returned")
    assert staff_rows.count() == 1
    assert staff_rows.get().meta["request_id"] == staff_loan.request_id
    # each path writes only its own return action for its own request
    assert AuditLog.objects.filter(action="public_tool.returned").count() == 1
    assert "admin_direct.returned" not in self_actions


def test_second_return_of_the_same_asset_is_refused_and_changes_nothing(monkeypatch):
    space, actor, product, loans = _world(monkeypatch)
    asset, qr, _loan = loans[0]
    return_tool(space, actor, qr.payload, evidence_id=make_return_evidence(space, actor).pk, remark="first")
    before = _state(product, asset)
    with pytest.raises(InvalidTransition):
        return_tool(space, actor, qr.payload, evidence_id=make_return_evidence(space, actor).pk, remark="again")
    assert _state(product, asset) == before == ("available", (1, 1, 0, 0, 0))
    assert AuditLog.objects.filter(action="public_tool.returned").count() == 1
