"""FIX-840 guard: a self-checkout return flips loan assets through the availability module, under locks."""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
RETURNS = BACKEND / "apps/hardware_requests/self_checkout_returns.py"
ASSETS = BACKEND / "apps/inventory/availability_assets.py"


def _func(path, name):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


def _calls(node):
    return [ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)]


def test_return_tool_has_no_queryset_update_on_assets():
    body = _func(RETURNS, "return_tool")
    assert not any(c.endswith(".update") for c in _calls(body)), "return_tool must not bulk-update asset rows"
    assert "InventoryAsset" not in RETURNS.read_text(encoding="utf-8")


def test_return_tool_routes_assets_through_availability():
    assert "availability.return_loaned_assets" in _calls(_func(RETURNS, "return_tool"))


def test_availability_flip_locks_and_only_touches_issued_assets():
    src = ast.unparse(_func(ASSETS, "return_loaned_assets"))
    assert "select_for_update()" in src
    assert "status=InventoryAsset.Status.ISSUED" in src
    assert "makerspace_id=makerspace_id" in src
    assert "in_atomic_block" in src


def test_availability_exports_the_flip():
    from apps.inventory import availability

    assert availability.return_loaned_assets is not None
