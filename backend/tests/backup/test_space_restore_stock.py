"""The shop's stock after a restore (backend-B16-r2 F6, F7; decision 2239)."""
import json
from types import SimpleNamespace

import pytest

from apps.backup import space_restore_stock as stock
from apps.backup.space_restore_plan import SpaceArchive, file_name


def _archive(root, **tables):
    (root / "tenant").mkdir()
    (root / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
    for label, rows in tables.items():
        (root / "tenant" / file_name(label.replace("__", "."))).write_text(json.dumps(rows))
    return SpaceArchive(root)


class _Movements:
    """(variant, kind, quantity) since the backup, answered as the two queries ask."""

    def __init__(self, rows):
        self.rows = rows

    exclude = order_by = lambda self, *_args, **_kwargs: self  # noqa: E731

    def filter(self, *, makerspace_id, kind__in):
        return _Movements([row for row in self.rows if row[1] in kind__in])

    def values_list(self, _name, flat=False):
        return [row[0] for row in self.rows] if flat else self

    def annotate(self, *_args):
        return [(variant, sum(row[2] for row in self.rows if row[0] == variant)) for variant, *_rest in self.rows]


def _shop(monkeypatch, movements, links):
    """``links``: the item each variant draws on now."""
    from apps.shop.models import ShopStockMovement, ShopVariant

    variants = [SimpleNamespace(pk=pk, linked_product_id=link, name="big", product=SimpleNamespace(name=f"Item {pk}"))
                for pk, link in links.items()]

    class Variants(list):
        select_related = order_by = lambda self, *_args: self  # noqa: E731

        def filter(self, *, pk__in):
            return Variants(row for row in self if row.pk in pk__in)

    monkeypatch.setattr(ShopStockMovement._meta, "base_manager", _Movements(movements))
    monkeypatch.setattr(ShopVariant._meta, "base_manager", Variants(variants))


def _item(pk, name, available):
    return {"pk": pk, "fields": {"name": name, "available_quantity": available}}


def test_what_the_shop_sold_since_comes_off_the_restored_count(tmp_path, monkeypatch):
    archive = _archive(tmp_path, inventory__InventoryProduct=[_item(1, "PLA", 10), _item(2, "Screws", 3), _item(3, "Tape", 5)])
    _shop(monkeypatch, [(11, "sale", -4), (12, "sale", -5), (13, "sale", -1), (13, "returned", 1)], {11: 1, 12: 2, 13: 3})
    assert stock.shop_sales_reapplied(SimpleNamespace(pk=1), archive) == [
        {"pk": 1, "name": "PLA", "backup": 10, "change": -4, "after": 6, "missing": 0},
        {"pk": 2, "name": "Screws", "backup": 3, "change": -5, "after": 0, "missing": 2}]


@pytest.mark.parametrize("then, now, movements, names", [
    (None, 1, [(11, "sale", -3)], ["PLA"]),  # sold its own stock, then linked
    (1, None, [(11, "sale", -3)], ["PLA"]),  # sold from the item, then unlinked
    (2, 1, [(11, "sale", -3)], ["PLA", "Screws"]),
    (1, 1, [(11, "restock", 3), (11, "sale", -3)], ["PLA"]),  # unlinked, stocked, linked again
], ids=["linked", "unlinked", "moved", "own stock between"])
def test_sales_that_may_belong_to_another_count_are_named_not_guessed(tmp_path, monkeypatch, then, now, movements, names):
    archive = _archive(tmp_path, inventory__InventoryProduct=[_item(1, "PLA", 10), _item(2, "Screws", 3)],
                       shop__ShopVariant=[{"pk": 11, "fields": {"linked_product": then}}])
    _shop(monkeypatch, movements, {11: now})
    space = SimpleNamespace(pk=1)
    assert stock.shop_sales_reapplied(space, archive) == []
    assert stock.shop_counts_to_check(space, archive) == [{"pk": 11, "name": "Item 11 - big", "items": names}]


def test_a_live_count_the_backup_does_not_replace_is_left_alone(tmp_path):
    assert stock.shop_sales_reapplied(SimpleNamespace(pk=1), _archive(tmp_path)) == []


@pytest.fixture
def world(tmp_path):
    from apps.inventory.models import InventoryProduct
    from apps.shop.models import ShopProduct, ShopVariant
    from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        buyer = make_user("stock-buyer")
        space, _request = seed_space("stock-space", buyer)

        def item(name):
            return InventoryProduct.objects.create(makerspace=space, name=name, is_consumable=True,
                                                   total_quantity=10, available_quantity=10)

        old = item("PLA")
        product = ShopProduct.objects.create(makerspace=space, name="Filament", slug="filament")
        variant = ShopVariant.objects.create(makerspace=space, product=product, name="1 kg", price=5, linked_product=old)
        yield SimpleNamespace(space=space, buyer=buyer, old=old, product=product, variant=variant, item=item,
                              archive=build_space_archive(space, tmp_path / "archive"))


@pytest.mark.django_db(transaction=True)
def test_a_sale_after_the_backup_is_taken_off_again(world):
    from apps.inventory.availability_shop import sell
    from apps.shop.models import ShopOrder
    from tests.backup.test_person_projection import _restore

    order = ShopOrder.objects.create(makerspace=world.space, buyer=world.buyer, currency="usd")
    sell(order, [(world.variant, 4)], actor=world.buyer)
    report = _restore(world.space, world.archive)
    world.old.refresh_from_db()
    assert (world.old.available_quantity, world.old.total_quantity) == (6, 6)
    assert [(row["name"], row["change"], row["missing"]) for row in report["shop_sales_reapplied"]] == [("PLA", -4, 0)]


@pytest.mark.django_db(transaction=True)
def test_a_variant_linked_to_newer_stock_is_unlinked_with_its_open_hold(world):
    from datetime import timedelta

    from django.utils import timezone

    from apps.backup.space_restore_preview import compute_preview
    from apps.inventory.availability_shop import hold_for_checkout
    from apps.shop.models import ShopCheckoutHold, ShopOrder, ShopVariant
    from tests.backup.test_person_projection import _restore

    newer = ShopVariant.objects.create(makerspace=world.space, product=world.product, name="2 kg", price=9,
                                       linked_product=world.item("PETG"))
    order = ShopOrder.objects.create(makerspace=world.space, buyer=world.buyer, currency="usd")
    hold_for_checkout(order, [(newer, 2)], expires_at=timezone.now() + timedelta(minutes=30))
    preview = compute_preview(world.space, world.archive)
    listed = [{"pk": newer.pk, "name": "Filament - 2 kg", "held": 2}]
    assert preview["blocked"] is False and preview["variants_unlinked"] == listed
    assert _restore(world.space, world.archive)["variants_unlinked"] == listed
    newer.refresh_from_db()
    assert (newer.linked_product_id, newer.held) == (None, 0)
    assert ShopCheckoutHold.objects.get(order=order).release_reason == "cancelled"
