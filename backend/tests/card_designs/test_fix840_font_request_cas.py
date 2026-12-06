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
    assert updates
    for call in updates:
        filter_call = call.func.value
        keywords = {k.arg for k in filter_call.keywords}
        assert {"pk", "state"} <= keywords, "update must be filtered by pk AND state=FAILED"


def test_only_a_winning_update_queues_the_weight():
    src = ast.unparse(_request_family())
    assert "if CardFont.objects.filter(pk=font.pk, state=CardFont.State.FAILED).update(" in src
