"""Source-shape helper for the FIX-839 concurrency guards: a lock/condition must stay inside a named function."""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def function_source(relative_path, qualified_name):
    path = BACKEND / relative_path
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    wanted = qualified_name.split(".")
    scope = tree.body
    node = None
    for part in wanted:
        node = next((n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and n.name == part), None)
        assert node is not None, f"{qualified_name} not found in {relative_path}"
        scope = node.body
    return ast.get_source_segment(text, node)


def assert_shape(relative_path, qualified_name, *needles):
    source = function_source(relative_path, qualified_name)
    for needle in needles:
        assert needle in source, f"{relative_path}:{qualified_name} lost `{needle}`"
