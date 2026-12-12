"""FIX-INV-3 (decision 1091 a/b): archive refuses an item still in use; a product-level stocktake count on an
individual item is refused before any adjustment (count units instead)."""
import pytest
from django.urls import reverse

from apps.inventory.models import InventoryAsset
from apps.operations.models import StocktakeLine, StocktakeSession
from tests.inventory.test_tracking_conversion_invflows import world
from tests.return_helpers import make_accepted_request

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_stocktake]


def archive(client, product):
    return client.patch(reverse("admin-inventory-detail", args=[product.pk]), {"is_archived": True}, format="json")


def test_idle_item_can_be_archived():
    _, _, client, product = world(False, slug="finv3-idle")
    assert archive(client, product).status_code == 200
    product.refresh_from_db()
    assert product.is_archived


def test_item_with_open_request_is_refused_with_named_blockers():
    space, _, client, product = world(False, slug="finv3-req")
    make_accepted_request(space, product, 1)
    response = archive(client, product)
    assert response.status_code == 409 and response.data["code"] == "archive_blocked"
    assert {row["code"] for row in response.data["blockers"]} >= {"open_request"}
    product.refresh_from_db()
    assert not product.is_archived


@pytest.mark.parametrize("bucket", ["reserved", "issued"])
def test_item_with_reserved_or_issued_stock_is_refused(bucket):
    _, _, client, product = world(False, slug=f"finv3-{bucket}", available_quantity=3, **{f"{bucket}_quantity": 1})
    response = archive(client, product)
    assert response.status_code == 409 and response.data["code"] == "archive_blocked"
    assert bucket in {row["code"] for row in response.data["blockers"]}
    product.refresh_from_db()
    assert not product.is_archived


def test_damaged_stock_alone_does_not_block_archiving():
    _, _, client, product = world(False, slug="finv3-dmg", available_quantity=3, damaged_quantity=1)
    assert archive(client, product).status_code == 200


def test_product_level_count_on_individual_item_is_refused_before_any_adjustment():
    space, actor, client, product = world(False, slug="finv3-count", tracking_mode="individual",
                                           total_quantity=1, available_quantity=1)
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="U1")
    session = StocktakeSession.objects.create(makerspace=space, started_by=actor)
    response = client.post(reverse("stocktake-count-lines", args=[session.pk]),
                           {"product_id": product.pk, "counted_quantity": 0}, format="json")
    assert response.status_code == 409
    assert response.data["code"] == "count_individual_by_unit"
    assert not StocktakeLine.objects.filter(stocktake=session).exists()
    product.refresh_from_db()
    assert product.available_quantity == 1
