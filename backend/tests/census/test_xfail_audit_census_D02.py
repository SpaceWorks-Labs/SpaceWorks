"""Round 5: only a reviewed product defect may carry a D02 expected failure."""
import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.area_api_contract
HERE = Path(__file__).parent
DEFECTS = {}


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


def test_every_owned_xfail_is_strict_narrow_and_has_a_product_fix():
    files = sorted(HERE.glob("*D02*.py")) + sorted((HERE / "adapters").glob("d02*.py"))
    found = {}
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            name = dotted(call.func)
            assert name not in {"pytest.xfail", "pytest.skip", "pytest.mark.skip", "pytest.mark.skipif"}, (
                path.name, call.lineno, "D02 gaps must fail honestly")
            if name != "pytest.mark.xfail":
                continue
            options = {kw.arg: kw.value for kw in call.keywords}
            assert isinstance(options.get("strict"), ast.Constant) and options["strict"].value is True
            assert dotted(options.get("raises")) == "ReplayMismatch"
            assert isinstance(options.get("reason"), ast.Constant)
            reason = options["reason"].value
            defect_id = reason.partition(":")[0]
            assert defect_id in DEFECTS, (path.name, call.lineno, reason)
            entry = DEFECTS[defect_id]
            path_name, line = entry["product"].rsplit(":", 1)
            product = HERE.parents[1] / path_name
            assert int(line) <= len(product.read_text(encoding="utf-8-sig").splitlines())
            assert entry["fix"].strip()
            owners = [node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                      and any(call in ast.walk(decorator) for decorator in node.decorator_list)]
            allowed = {entry["test"]} | ({entry["conflict_test"]} if "conflict_test" in entry else set())
            assert len(owners) == 1 and owners[0] in allowed
            owner = (path.name, owners[0])
            assert owner not in found.setdefault(defect_id, set()), "Duplicate marker on the same proof"
            found[defect_id].add(owner)
    assert found == {}
