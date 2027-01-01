"""backend-B24 F3 (decision 2209): a purchase that was ever received cannot go back or be deleted."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.procurement.models import ToBuyItem, ToBuyReceipt
from apps.procurement.services_bought import stamp_progress
from apps.procurement.views_items import ever_received
from tests.procurement.test_flow_lend_states import _item


def test_a_cancelled_purchase_still_counts_as_received():
    assert ever_received(ToBuyItem(status="received"))
    assert ever_received(ToBuyItem(status="cancelled", received_at=timezone.now()))
    assert not ever_received(ToBuyItem(status="cancelled"))
    assert not ever_received(ToBuyItem(status="ordered"))


@pytest.mark.parametrize("status,previous,stamped", [
    ("received", None, {"received_at", "purchaser"}), ("ordered", None, {"ordered_at", "purchaser"}),
    ("requested", None, set()), ("cancelled", "received", {"received_at", "purchaser"}),
    ("received", "received", set()), ("cancelled", "ordered", set())])
def test_every_step_into_or_out_of_received_is_dated(monkeypatch, status, previous, stamped):
    saved = []
    monkeypatch.setattr(ToBuyItem, "save", lambda self, update_fields: saved.extend(update_fields))
    item, buyer = ToBuyItem(status=status), User(pk=7)
    stamp_progress(item, buyer, previous)
    assert set(saved) == (stamped | {"updated_at"} if stamped else set())
    assert (item.received_at is not None) == ("received_at" in stamped)
    assert item.purchaser_id == (7 if stamped else None)


@pytest.mark.django_db
@pytest.mark.parametrize("source", ["created", "undated"])
def test_a_purchase_received_without_an_order_step_is_locked_too(source):
    """backend-B24 r2 F4: entered as received, or received before dates existed."""
    client, item = _item(f"b24-{source}", status="received")
    if source == "created":
        made = client.post(reverse("procurement:to-buy-list", args=[item.makerspace_id]),
                           {"name": "Vice", "quantity": 1, "status": "received"}, format="json")
        assert made.status_code == 201 and made.data["received_at"] and made.data["purchaser"], made.data
        item = ToBuyItem.objects.get(pk=made.data["id"])
    receipt = ToBuyReceipt.objects.create(to_buy_item=item, object_key=f"procurement/b24/{source}.pdf")
    path = f"/api/v1/procurement/to-buy/{item.pk}"
    assert client.patch(path, {"status": "cancelled"}, format="json").status_code == 200
    refused = [client.delete(path), client.patch(path, {"status": "requested"}, format="json"),
               client.delete(reverse("procurement:to-buy-receipt-detail", args=[receipt.pk]))]
    assert [reply.status_code for reply in refused] == [409, 409, 409]
    assert ToBuyReceipt.objects.filter(pk=receipt.pk, to_buy_item=item).exists()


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
    refused = client.delete(reverse("procurement:to-buy-receipt-detail", args=[receipt.pk]))
    assert (refused.status_code, refused.data["code"]) == (409, "purchase_receipt_locked")
    assert ToBuyReceipt.objects.filter(pk=receipt.pk, to_buy_item=item).exists()
    assert client.patch(path, {"status": "received"}, format="json").status_code == 200


def test_the_control_console_keeps_a_received_purchases_receipt(monkeypatch):
    from django.contrib.admin import site

    from apps.procurement.admin import ToBuyReceiptAdmin
    from config.admin_access import SuperuserOnlyModelAdmin
    monkeypatch.setattr(SuperuserOnlyModelAdmin, "has_delete_permission", lambda self, request, obj=None: True)
    monkeypatch.setattr("apps.procurement.services_bought.purchase_recorded", lambda item, **_more: False)
    admin = ToBuyReceiptAdmin(ToBuyReceipt, site)
    kept = ToBuyReceipt(to_buy_item=ToBuyItem(status="cancelled", received_at=timezone.now()))
    assert not admin.has_delete_permission(None, kept)
    assert admin.has_delete_permission(None, ToBuyReceipt(to_buy_item=ToBuyItem(status="ordered")))
    assert admin.has_delete_permission(None)
