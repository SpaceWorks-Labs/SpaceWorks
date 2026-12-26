"""CX9 C6 cell 199 (shop): stock-moving writers, append-only movements, one sale charge, case-only refunds.

* Writer census (drift-guarded): every source line under backend/apps that assigns ``on_hand``/``held``
  or writes a ``ShopStockMovement`` row lives in ``inventory/availability_shop.py`` (the inventory
  module owns all quantity math; CLAUDE.md rule 2). Its restore sibling may only drop the holds of a
  variant it unlinks, and only ``apps.backup`` may import it (decision 2239). Staff serializers keep both counters read-only.
* Append-only: raw UPDATE of history columns is refused (cited DB guard proof). A raw DELETE or an
  ORM queryset delete of a recorded movement is NOT refused (the guard is BEFORE UPDATE only, and the
  model only guards save()): pinned CENSUS-D14-4.
* One ledger Payment per sale (idempotent key), returns open a case and move no money, direct refund
  routes refuse shop sales, decline never moves money: cited exact proofs.
"""
import ast
from pathlib import Path

import pytest
from django.db import connection, transaction
from django.db.utils import DatabaseError

from tests.census.cited_proofs_cx9_recon import assert_cited

pytestmark = [pytest.mark.area_shop]
APPS = Path(__file__).resolve().parents[2] / "apps"
OWNER = "inventory/availability_shop.py"
RESTORE = "inventory/availability_shop_restore.py"
SLOTS = "operations/download_slots.py"  # its `held` is a flag of an in-memory download slot
CITED = (
    ("tests/shop/test_cross_audit_order_conditions_cx9_wp5.py::test_stock_movement_database_guard_rejects_bulk_history_rewrite",
     ("shop stock movements are append-only",)),
    ("tests/shop/test_stock_math.py::test_movements_are_append_only", ()),
    ("tests/shop/test_stock_math.py::test_stock_never_goes_below_zero_or_below_holds", ()),
    ("tests/shop/test_stock_math.py::test_two_concurrent_checkouts_for_the_last_unit_sell_it_once", ()),
    ("tests/shop/test_order_idempotency_b10.py::test_the_same_key_returns_the_first_order_and_one_charge", ()),
    ("tests/shop/test_shop_ledger.py::test_a_sale_is_income_in_the_shop_domain_of_the_ledger", ()),
    ("tests/shop/test_shop_ledger.py::test_a_free_item_raises_no_charge", ()),
    ("tests/shop/test_returns_refunds.py::test_a_return_opens_a_case_and_moves_no_money", ()),
    ("tests/shop/test_returns_refunds.py::test_direct_refund_routes_refuse_shop_sales", ()),
    ("tests/shop/test_hold_return_refund_coordination.py::test_rail_on_refund_failure_and_replay_never_restock_or_credit_twice", ()),
    ("tests/payments/test_cross_audit_refund_decisions_cx9_wp5.py::test_decision_replay_is_exactly_once_and_decline_never_moves_money", ()),
)


def _stock_writers():
    found = set()
    for path in APPS.rglob("*.py"):
        rel = path.relative_to(APPS).as_posix()
        if "/migrations/" in rel:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AugAssign) else []
            if any(isinstance(t, ast.Attribute) and t.attr in {"on_hand", "held"} for t in targets):
                found.add(rel)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                kwargs = {k.arg for k in node.keywords}
                if node.func.attr in {"update", "bulk_update"} and kwargs & {"on_hand", "held"}:
                    found.add(rel)
                if node.func.attr in {"create", "bulk_create"} and "ShopStockMovement" in ast.unparse(node.func.value):
                    found.add(rel)
    return found


def test_only_the_inventory_shop_module_moves_shop_stock_and_proofs_are_cited():
    from apps.shop.serializers_staff import ShopStaffVariantSerializer
    assert _stock_writers() - {SLOTS} == {OWNER, RESTORE}, "a shop stock writer outside availability_shop bypasses the quantity owner"
    slots = (APPS / SLOTS).read_text(encoding="utf-8").lower()
    assert "shop" not in slots and "variant" not in slots and "models" not in slots
    assert {"on_hand", "held"} <= set(ShopStaffVariantSerializer.Meta.read_only_fields)
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def test_the_restore_sibling_only_drops_holds_and_only_the_backup_uses_it():
    tree = ast.parse((APPS / RESTORE).read_text(encoding="utf-8"))
    counters = [(k.arg, ast.unparse(k.value)) for node in ast.walk(tree) if isinstance(node, ast.Call)
                for k in node.keywords if k.arg in {"on_hand", "held"}]
    assert counters == [("held", "0")]
    assert not any(isinstance(node, ast.Attribute) and node.attr in {"on_hand", "held"} for node in ast.walk(tree))
    assert "ShopStockMovement" not in {getattr(node, "id", getattr(node, "name", None)) for node in ast.walk(tree)}
    users = {path.relative_to(APPS).as_posix() for path in APPS.rglob("*.py")
             if "availability_shop_restore" in path.read_text(encoding="utf-8")}
    assert users and all(user.startswith("backup/") for user in users)


def _movement():
    from apps.shop.models import ShopStockMovement
    from tests.shop.route_fixtures_cx11b_g5 import seed
    s = seed(False)
    return ShopStockMovement.objects.filter(variant=s.variant).order_by("pk").first()


@pytest.mark.django_db
@pytest.mark.parametrize("how", ["raw_delete", "queryset_delete"])
def test_a_recorded_stock_movement_cannot_be_deleted(how):
    from apps.shop.models import ShopStockMovement
    movement = _movement()
    assert movement is not None
    before = list(ShopStockMovement.objects.filter(pk=movement.pk).values())
    with pytest.raises(DatabaseError) as failure, transaction.atomic():
        if how == "raw_delete":
            with connection.cursor() as cursor:
                cursor.execute(f"DELETE FROM {connection.ops.quote_name(ShopStockMovement._meta.db_table)} WHERE id = %s",
                               [movement.pk])
        else:
            ShopStockMovement.objects.filter(pk=movement.pk).delete()
    assert (getattr(failure.value.__cause__, "sqlstate", None)
            or getattr(failure.value.__cause__, "pgcode", None)) == "P0001"
    assert list(ShopStockMovement.objects.filter(pk=movement.pk).values()) == before
