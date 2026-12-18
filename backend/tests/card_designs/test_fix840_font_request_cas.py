"""FIX-840 guard: request_family flips FAILED -> PENDING with a compare-and-set, never blindly."""
import ast
from pathlib import Path

FETCH = Path(__file__).resolve().parents[2] / "apps/card_designs/font_fetch.py"


def _request_family():
    tree = ast.parse(FETCH.read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "request_family")


def test_update_filters_on_failed_state():
    updates = [n for n in ast.walk(_request_family()) if isinstance(n, ast.Call)
               and ast.unparse(n.func).endswith(".update")]
    assert len(updates) == 1
    lookup = updates[0].func.value
    assert ast.unparse(lookup.func) == "CardFont.objects.filter"
    assert {kw.arg: ast.unparse(kw.value) for kw in lookup.keywords} == {
        "pk": "font.pk", "state": "font.state", "requested_at": "font.requested_at",
    }


def test_only_a_winning_update_queues_the_weight():
    winners = [node for node in ast.walk(_request_family()) if isinstance(node, ast.If)
               and isinstance(node.test, ast.Call) and ast.unparse(node.test.func).endswith(".update")]
    assert len(winners) == 1
    assert [ast.unparse(statement) for statement in winners[0].body] == ["pending.append(weight)"]
    assert winners[0].orelse == []
