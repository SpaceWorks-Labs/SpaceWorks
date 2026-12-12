"""FLOW-LEND (decision 1139): marking a To-Buy item bought x every ToBuyItem status."""
import pytest

from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models_ledger_entries import LedgerEntry
from apps.procurement.models import ToBuyItem
from tests.procurement.test_mark_bought import space_with, url
from tests.return_helpers import authenticated_client, make_member, make_product

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("status", ToBuyItem.Status.values)
def test_mark_bought_acts_only_on_an_open_item_and_credits_the_stock_exactly_once(status):
    space = space_with(f"flend-bought-{status}")
    manager = make_member(f"flend-bought-im-{status}", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    product = make_product(space, name="Glue", available_quantity=2, total_quantity=2, is_consumable=True)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Glue", quantity=10,
                                    source_product=product, status=status)
    body = {"amount": "45.50", "method": "upi", "reference": "UPI-1"}
    response = authenticated_client(manager).post(url(item), body, format="json")
    item.refresh_from_db()
    product.refresh_from_db()
    if status in {"requested", "approved", "ordered"}:
        assert response.status_code == 200, response.content
        assert item.status == "received" and product.available_quantity == 12
        assert LedgerEntry.objects.filter(source_kind="procurement.to_buy", source_id=str(item.pk)).count() == 1
        return
    assert response.status_code == 400, response.content
    assert item.status == status and product.available_quantity == 2
    assert not LedgerEntry.objects.filter(source_kind="procurement.to_buy").exists()


def _item(slug, **extra):
    space = space_with(slug)
    manager = make_member(f"{slug}-im", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Glue", quantity=1, **extra)
    return authenticated_client(manager), item


@pytest.mark.parametrize("target", ["requested", "cancelled", "ordered"])
def test_a_purchase_moved_to_inventory_cannot_be_reopened_or_cancelled(target):
    from django.utils import timezone
    client, item = _item(f"flend-b2-{target}", status="received", moved_to_inventory_at=timezone.now())
    response = client.patch(f"/api/v1/procurement/to-buy/{item.pk}", {"status": target}, format="json")
    item.refresh_from_db()
    assert response.status_code == 409 and response.data["code"] == "purchase_moved_to_inventory", response.content
    assert item.status == "received"


def test_a_moved_purchase_still_accepts_a_non_status_edit_and_a_received_one_can_still_change_status():
    from django.utils import timezone
    client, item = _item("flend-b2-ok", status="received", moved_to_inventory_at=timezone.now())
    assert client.patch(f"/api/v1/procurement/to-buy/{item.pk}", {"name": "Glue 2"}, format="json").status_code == 200
    client2, item2 = _item("flend-b2-ok2", status="received")
    assert client2.patch(f"/api/v1/procurement/to-buy/{item2.pk}", {"status": "cancelled"}, format="json").status_code == 200


@pytest.mark.parametrize("status", ToBuyItem.Status.values)
def test_delete_is_refused_after_receipt_and_keeps_the_row(status):
    client, item = _item(f"flend-b3-{status}", status=status)
    response = client.delete(f"/api/v1/procurement/to-buy/{item.pk}")
    if status == "received":
        assert response.status_code == 409 and response.data["code"] == "purchase_received_cannot_delete"
        assert ToBuyItem.objects.filter(pk=item.pk).exists()
    else:
        assert response.status_code == 204


@pytest.mark.parametrize("status", ToBuyItem.Status.values)
def test_refill_consumable_acts_only_on_a_received_item(status, django_capture_on_commit_callbacks):
    from decimal import Decimal

    from tests.procurement.test_mod1_refill_http import _setup, _url
    space, boss, row, item = _setup(f"flend-refill-{status}", django_capture_on_commit_callbacks)
    ToBuyItem.objects.filter(pk=item.pk).update(status=status)
    response = authenticated_client(boss).post(_url(item), {"amount": "100"}, format="json")
    row.refresh_from_db()
    if status == "received":
        assert response.status_code == 200, response.content
        assert row.remaining == Decimal("105")
        return
    assert response.status_code == 400 and list(response.json()) == ["status"], response.content
    assert row.remaining == Decimal("5")


@pytest.mark.parametrize("status", ToBuyItem.Status.values)
def test_a_plain_field_edit_is_allowed_in_every_status_and_never_moves_stock(status):
    client, item = _item(f"flend-edit-{status}", status=status)
    response = client.patch(f"/api/v1/procurement/to-buy/{item.pk}", {"name": f"Edited {status}"}, format="json")
    item.refresh_from_db()
    assert response.status_code == 200 and item.name == f"Edited {status}" and item.status == status, response.content
