"""D15 notice proof for `to_buy_created`.

The real writer is the stock change itself: a consumable crossing its reorder point makes the availability module
schedule the automatic To-Buy draft, which announces it to the staff who hold the stock actions (edit inventory or
manage printing). The rows written are `NotificationEnvelope`s (source `machines.procurement`, audience `staff`).
A replayed crossing, a non-consumable and a switched-off To-Buy desk raise no second draft and no second notice.
"""
import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.procurement.models import ToBuyItem
from tests.account_split.p1_helpers import staff
from tests.inventory.test_auto_tobuy import consumable, make_space, use
from tests.return_helpers import make_member, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _rows(space):
    return NotificationEnvelope.objects.filter(makerspace=space, event="to_buy_created")


def test_to_buy_created_tells_exactly_the_stock_staff_once_and_a_replay_or_refused_draft_adds_none(
        django_capture_on_commit_callbacks):
    key = "to_buy_created"
    space = make_space("d15-to-buy")
    manager = make_member("d15-buy-manager", space)
    inventory, _m = staff(space, "d15-buy-inventory", role="inventory_manager", email="d15-inv@example.test")
    handover, _m2 = staff(space, "d15-buy-handover", role="handover", email="d15-hand@example.test")
    other_space = make_space("d15-to-buy-other")
    foreign = make_member("d15-buy-foreign", other_space)
    lent = make_product(space, name="Lent kit", available_quantity=10, total_quantity=10, reorder_point=3)
    product = consumable(space)
    assert not _rows(space).exists()
    with django_capture_on_commit_callbacks(execute=True):
        use(manager, lent, 8)  # not a consumable: no draft, so nothing to announce
    assert not ToBuyItem.objects.filter(source_product=lent).exists() and not _rows(space).exists()
    with django_capture_on_commit_callbacks(execute=True):
        product = use(manager, product, 7)  # 10 -> 3: at the reorder point
    item = ToBuyItem.objects.get(source_product=product)
    rows = _rows(space)
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {manager.pk, inventory.pk}
    assert set(rows.values_list("event", flat=True)) == {key}
    assert set(rows.values_list("audience", flat=True)) == {"staff"}
    assert set(rows.values_list("source_kind", flat=True)) == {"machines.procurement"}
    assert set(rows.values_list("source_id", flat=True)) == {str(item.pk)}
    assert not rows.filter(recipient__in=[handover, foreign]).exists()  # no stock action / another tenant
    with django_capture_on_commit_callbacks(execute=True):
        use(manager, product, 1)  # still below the point: an open draft exists, so no second one
    assert ToBuyItem.objects.filter(source_product=product).count() == 1
    assert _rows(space).count() == 2
    space.enabled_features = [feature for feature in space.enabled_features if feature != "inventory.tobuy"]
    space.save(update_fields=["enabled_features"])
    other = make_product(space, name="Bolts", available_quantity=10, total_quantity=10, is_consumable=True,
                         reorder_point=3, reorder_quantity=20, is_public=False)
    with django_capture_on_commit_callbacks(execute=True):
        use(manager, other, 8)  # the To-Buy desk is off: no draft and no notice
    assert not ToBuyItem.objects.filter(source_product=other).exists()
    assert _rows(space).count() == 2
