"""86590c4b3 follow-up: these clean-ups take a strong space lock, so their storage delete must be outside it.

Static, so it needs no database.
"""
import ast
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parents[1] / "apps"
FUNCTIONS = [
    ("card_designs/tasks.py", "purge_expired_card_job_results"),
    ("card_designs/job_outputs.py", "discard_parts"),
    ("admin_api/tasks.py", "purge_expired_import_payloads"),
]
DELETES = {"delete", "delete_object", "_delete_import_upload"}


def _inside(node, locked):
    if isinstance(node, ast.With) and any("atomic" in ast.dump(item.context_expr) for item in node.items):
        locked = True
    if locked and isinstance(node, ast.Call) and node.args:
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name in DELETES:
            yield name, node.lineno
    for child in ast.iter_child_nodes(node):
        yield from _inside(child, locked)


@pytest.mark.parametrize("path,name", FUNCTIONS)
def test_the_delete_is_outside_every_transaction(path, name):
    tree = ast.parse((APPS / path).read_text(encoding="utf-8"))
    function = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    assert any("_delete" in ast.dump(n) or "'delete'" in ast.dump(n) for n in function.body)
    calls = list(_inside(function, False))
    assert not calls, f"{path}::{name} deletes inside a transaction: {calls}"
