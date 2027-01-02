"""Pure AST discovery of ID inputs; no application import or test execution."""
import ast
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

# These are syntactic input kinds, not route exemptions. A reviewer can verify
# each declaration without accepting a guessed security policy for a whole app.
SOURCE_EXEMPTIONS = {
    "read_only_related": "DRF excludes explicitly read-only related fields from validated_data.",
}


def id_name(value):
    return isinstance(value, str) and (value in {"pk", "id"} or value.endswith(("_id", "_ids")))


def call_name(node):
    return getattr(node.func, "attr", getattr(node.func, "id", ""))


@lru_cache(maxsize=1)
def source_trees():
    return tuple((path.relative_to(BACKEND).as_posix(),
                  ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path)))
                 for path in sorted((BACKEND / "apps").rglob("*.py"))
                 if "migrations" not in path.parts)


def raw_input(node, aliases):
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.BoolOp):
        return any(raw_input(value, aliases) for value in node.values)
    if isinstance(node, ast.Call):
        if (call_name(node) == "getattr" and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in {"data", "query_params", "GET", "POST"}):
            return "request" in ast.unparse(node.args[0])
        if call_name(node) == "dict" and node.args:
            return raw_input(node.args[0], aliases)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "copy":
            return raw_input(node.func.value, aliases)
    return (isinstance(node, ast.Attribute) and node.attr in {"data", "query_params", "GET", "POST"}
            and "request" in ast.unparse(node.value))


def function_inputs(node, relative):
    """Follow local aliases of request.data/query_params, including subscripts."""
    aliases, changed = set(), True
    nodes = tuple(ast.walk(node))
    while changed:
        previous = set(aliases)
        for item in nodes:
            if isinstance(item, ast.Assign) and raw_input(item.value, aliases):
                aliases.update(target.id for target in item.targets if isinstance(target, ast.Name))
        changed = previous != aliases
    for item in nodes:
        if (isinstance(item, ast.Call) and isinstance(item.func, ast.Attribute)
                and item.func.attr in {"get", "getlist", "pop"} and item.args
                and isinstance(item.args[0], ast.Constant)
                and raw_input(item.func.value, aliases) and id_name(item.args[0].value)):
            yield relative, item.lineno, item.args[0].value
        if (isinstance(item, ast.Subscript) and isinstance(item.slice, ast.Constant)
                and raw_input(item.value, aliases) and id_name(item.slice.value)):
            yield relative, item.lineno, item.slice.value


@lru_cache(maxsize=1)
def source_inventory():
    rows = {key: set() for key in (
        "related_fields", "readonly_related", "id_reads", "input_id_reads",
        "url_declarations", "declared_id_fields", "serializer_classes",
    )}
    for relative, tree in source_trees():
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                rows["input_id_reads"].update(function_inputs(node, relative))
            if isinstance(node, ast.ClassDef):
                if any("Serializer" in ast.unparse(base) for base in node.bases):
                    rows["serializer_classes"].add((relative, node.lineno, node.name))
                for assignment in node.body:
                    if not isinstance(assignment, ast.Assign) or not isinstance(assignment.value, ast.Call):
                        continue
                    constructor = call_name(assignment.value)
                    for target in assignment.targets:
                        if isinstance(target, ast.Name) and constructor.endswith("Field") and id_name(target.id):
                            rows["declared_id_fields"].add((relative, assignment.lineno, node.name, target.id))
            if not isinstance(node, ast.Call):
                continue
            name = call_name(node)
            if name in {"path", "re_path"} and node.args and isinstance(node.args[0], ast.Constant):
                rows["url_declarations"].add((relative, node.lineno, node.args[0].value))
            if name.endswith("RelatedField"):
                entry = relative, node.lineno, name
                rows["related_fields"].add(entry)
                if any(keyword.arg == "read_only" and isinstance(keyword.value, ast.Constant)
                       and keyword.value.value is True for keyword in node.keywords):
                    rows["readonly_related"].add(entry)
            if name == "get" and node.args and isinstance(node.args[0], ast.Constant):
                key = node.args[0].value
                if id_name(key):
                    rows["id_reads"].add((relative, node.lineno, key))
    return {key: tuple(sorted(values)) for key, values in rows.items()}
