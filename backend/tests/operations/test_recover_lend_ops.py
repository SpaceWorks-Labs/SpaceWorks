"""RECOVER-LEND (decision 1217): stocktake, transfer and QR-batch cells CITE-AUDIT left uncovered.

* stocktake-resolve-scan x every session status: a scan lookup is a read, so every status answers the same and
  nothing is written (the status gate lives on the count/complete/approve/apply routes).
* /control/ stocktake count page x every session status: only draft and counting take a line.
* /control/ stock transfer page x every unit status: the form names a product and a quantity, never a unit, so an
  individually tracked item is refused whatever state its unit is in, and nothing moves.
* /control/ "apply stocktake adjustments" on an approved session.
"""
import pytest
from django.contrib import messages
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.operations.models import StockTransfer, StocktakeLedgerEntry, StocktakeLine, StocktakeSession
from tests.modules.switch_matrix_object_helpers import object_world
from tests.operations.census_support_cx9_wp1r3a import audit_delta
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_product, make_space
from tests.test_admin_parity_actions import admin_client, make_superadmin, post_action

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("status", StocktakeSession.Status.values)
def test_resolve_scan_answers_the_same_in_every_session_status_and_writes_nothing(status, native):
    space, client, objects = object_world(native)
    session = objects["stocktake"]
    product = make_product(space, name="Scanned drill")
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    StocktakeSession.objects.filter(pk=session.pk).update(status=status)
    before, audits = snapshot(), AuditLog.objects.count()
    response = send(client, "POST", reverse("stocktake-resolve-scan", args=[session.pk]), {"payload": qr.payload})
    assert response.status_code == 200, response.data
    assert response.data == {"type": "product", "product_id": product.pk, "name": "Scanned drill"}
    assert snapshot() == before
    assert audit_delta(audits) == []
    miss = send(client, "POST", reverse("stocktake-resolve-scan", args=[session.pk]), {"payload": "not-a-qr"})
    assert miss.status_code == 404 and snapshot() == before


@pytest.mark.parametrize("status", StocktakeSession.Status.values)
def test_the_control_count_page_takes_a_line_only_while_the_session_is_draft_or_counting(status):
    operator = make_superadmin(f"rcl-count-{status}")
    space = make_space(f"rcl-count-{status}")
    product = make_product(space, total_quantity=4, available_quantity=4)
    session = StocktakeSession.objects.create(makerspace=space, started_by=operator, status=status)
    url = reverse("admin:operations_stocktakesession_count", args=[session.pk])
    body = {"product": product.pk, "counted_quantity": "3", "condition": StocktakeLine.Condition.AVAILABLE}
    client = admin_client(operator)  # sign in first: the login itself writes an audit row
    before, audits = snapshot(), AuditLog.objects.count()
    response = client.post(url, body, follow=status not in {"draft", "counting"})
    if status in {"draft", "counting"}:
        assert response.status_code == 302
        line = StocktakeLine.objects.get(stocktake=session)
        assert (line.product_id, line.expected_quantity, line.counted_quantity, line.variance_quantity) == (product.pk, 4, 3, -1)
        assert audit_delta(audits).count("stocktake.line_counted") == 1
        return
    assert response.redirect_chain == [(reverse("admin:operations_stocktakesession_change", args=[session.pk]), 302)]
    assert snapshot() == before and not StocktakeLine.objects.filter(stocktake=session).exists()
    shown = [(m.level, str(m)) for m in get_messages(response.wsgi_request)]
    assert shown == [(messages.ERROR, "Count lines can only be added while a stocktake is draft or counting.")]


@pytest.mark.parametrize("status", InventoryAsset.Status.values)
def test_the_control_transfer_page_cannot_move_an_individually_tracked_unit_in_any_status(status):
    operator = make_superadmin(f"rcl-transfer-{status}")
    space = make_space(f"rcl-transfer-{status}")
    product = make_product(space, name="Serial router", tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Unit-1")
    InventoryAsset.objects.filter(pk=asset.pk).update(status=status)
    shelf = Box.objects.create(makerspace=space, label="Other shelf")
    client = admin_client(operator)
    before = snapshot()
    response = client.post(reverse("admin:operations_stocktransfer_add"), {
        "source_makerspace": space.pk, "destination_container": shelf.pk, "product": product.pk, "quantity": "1",
        "reason": "Move the unit"})
    assert response.status_code == 200
    assert "Individual-tracked products must be moved by asset." in response.content.decode()
    assert not StockTransfer.objects.exists()
    assert snapshot() == before
    asset.refresh_from_db()
    product.refresh_from_db()
    assert asset.status == status and (product.available_quantity, product.total_quantity) == (1, 1)


def test_the_control_apply_action_applies_an_approved_session_and_refuses_every_other_status():
    operator = make_superadmin("rcl-apply-super")
    space = make_space("rcl-apply")
    product = make_product(space, total_quantity=10, available_quantity=10)
    url = reverse("admin:operations_stocktakesession_changelist")
    client = admin_client(operator)
    for status in StocktakeSession.Status.values:
        session = StocktakeSession.objects.create(makerspace=space, started_by=operator, status=status,
                                                  approval_required=True)
        StocktakeLine.objects.create(stocktake=session, product=product, expected_quantity=10,
                                     counted_quantity=8, variance_quantity=-2)
        before, audits = snapshot(), AuditLog.objects.count()
        response = post_action(client, url, "apply_adjustments_selected", session)
        shown = [(m.level, str(m)) for m in get_messages(response.wsgi_request)]
        session.refresh_from_db()
        product.refresh_from_db()
        if status == "approved":
            assert session.status == "applied" and (product.available_quantity, product.total_quantity) == (8, 8)
            assert audit_delta(audits) == ["stocktake.adjustments_applied"]
            assert list(StocktakeLedgerEntry.objects.filter(stocktake=session).values_list("bucket", "delta")) == [("available", -2)]
            assert shown == [(messages.SUCCESS, "Applied adjustments for 1 stocktake(s).")]
            InventoryProduct.objects.filter(pk=product.pk).update(total_quantity=10, available_quantity=10)
            continue
        assert snapshot() == before and session.status == status
        assert shown == [(messages.ERROR, f"{session.pk}: Only approved stocktakes can be applied.")]


def test_a_foreign_space_answers_a_qr_batch_create_exactly_like_a_missing_space_and_home_creates():
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for, response_pair
    space, other = live_space("rcl-batch-home", MODULE_KEYS), live_space("rcl-batch-away", MODULE_KEYS)
    client = client_for(staff_account(space, "rcl-batch-sm", "space_manager"), space, False)
    before = snapshot()
    foreign = client.post(reverse("qr-print-batches", args=[other.pk]), {"title": "Labels"}, format="json")
    missing = client.post(reverse("qr-print-batches", args=[other.pk + 100000]), {"title": "Labels"}, format="json")
    assert response_pair(foreign) == response_pair(missing) == (404, "not_found")
    assert foreign.data == missing.data and snapshot() == before
    home = client.post(reverse("qr-print-batches", args=[space.pk]), {"title": "Labels"}, format="json")
    assert home.status_code == 201, home.data  # the home control: the same route answers a non-404
