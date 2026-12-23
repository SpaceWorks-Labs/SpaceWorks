"""backend-B24 F3 (decision 2209): a purchase that was ever received cannot go back or be deleted."""
import pytest
from django.utils import timezone

from apps.procurement.models import ToBuyItem, ToBuyReceipt
from apps.procurement.views_items import ever_received
from tests.procurement.test_flow_lend_states import _item


def test_a_cancelled_purchase_still_counts_as_received():
    assert ever_received(ToBuyItem(status="received"))
    assert ever_received(ToBuyItem(status="cancelled", received_at=timezone.now()))
    assert not ever_received(ToBuyItem(status="cancelled"))
    assert not ever_received(ToBuyItem(status="ordered"))


@pytest.mark.django_db
@pytest.mark.parametrize("target", ["requested", "approved", "ordered"])
@pytest.mark.parametrize("via_cancelled", [False, True])
def test_a_received_purchase_never_goes_back(target, via_cancelled):
    client, item = _item("b24-back", status="ordered")
    path = f"/api/v1/procurement/to-buy/{item.pk}"
    assert client.patch(path, {"status": "received"}, format="json").status_code == 200
    if via_cancelled:
        assert client.patch(path, {"status": "cancelled"}, format="json").status_code == 200
    reply = client.patch(path, {"status": target}, format="json")
    item.refresh_from_db()
    assert (reply.status_code, reply.data["code"]) == (409, "purchase_received_status_locked")
    assert item.status == ("cancelled" if via_cancelled else "received")


@pytest.mark.django_db
def test_a_cancelled_received_purchase_keeps_its_row_and_receipts():
    client, item = _item("b24-keep", status="cancelled", received_at=timezone.now())
    receipt = ToBuyReceipt.objects.create(to_buy_item=item, object_key="procurement/b24/bill.pdf")
    path = f"/api/v1/procurement/to-buy/{item.pk}"
    assert client.delete(path).data["code"] == "purchase_received_cannot_delete"
    from django.urls import reverse
    refused = client.delete(reverse("procurement:to-buy-receipt-detail", args=[receipt.pk]))
    assert (refused.status_code, refused.data["code"]) == (409, "purchase_receipt_locked")
    assert ToBuyReceipt.objects.filter(pk=receipt.pk, to_buy_item=item).exists()
    assert client.patch(path, {"status": "received"}, format="json").status_code == 200


def test_the_control_console_keeps_a_received_purchases_receipt(monkeypatch):
    from django.contrib.admin import site

    from apps.procurement.admin import ToBuyReceiptAdmin
    from config.admin_access import SuperuserOnlyModelAdmin
    monkeypatch.setattr(SuperuserOnlyModelAdmin, "has_delete_permission", lambda self, request, obj=None: True)
    monkeypatch.setattr("apps.procurement.services_bought.purchase_recorded", lambda item: False)
    admin = ToBuyReceiptAdmin(ToBuyReceipt, site)
    kept = ToBuyReceipt(to_buy_item=ToBuyItem(status="cancelled", received_at=timezone.now()))
    assert not admin.has_delete_permission(None, kept)
    assert admin.has_delete_permission(None, ToBuyReceipt(to_buy_item=ToBuyItem(status="ordered")))
    assert admin.has_delete_permission(None)
