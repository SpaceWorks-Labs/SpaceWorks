"""FIX-840 guard: every ApiClient PATCH re-reads the row under FOR UPDATE before the full save."""
import ast
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[2] / "apps/admin_api/api_client_views.py"


def _perform_update():
    tree = ast.parse(VIEWS.read_text(encoding="utf-8"))
    cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "ApiClientDetailView")
    return next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "perform_update")


def test_lock_is_unconditional_inside_the_atomic_block():
    func = _perform_update()
    atomic = next(n for n in ast.walk(func) if isinstance(n, ast.With)
                  and "transaction.atomic" in ast.unparse(n.items[0]))
    top_level_lock = [
        s for s in atomic.body
        if isinstance(s, ast.Assign) and "select_for_update()" in ast.unparse(s.value)
    ]
    assert top_level_lock, "select_for_update must not sit behind an if (stale full-save race)"


def test_lock_precedes_the_save():
    src = ast.unparse(_perform_update())
    assert src.index("select_for_update()") < src.index("serializer.save()")
