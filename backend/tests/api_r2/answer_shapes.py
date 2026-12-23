"""What a view really returns, read from its code, for `test_answer_shapes.py`.

Follows `return Response(...)` through the view's own helpers and says which kind of body each success has:
`array`, `page` (count and results), `results`, `object`, `scalar` or `empty`. A body it cannot tell is left out.
"""
import ast
import inspect
import textwrap

STATUS = {"HTTP_200_OK": 200, "HTTP_201_CREATED": 201, "HTTP_202_ACCEPTED": 202, "HTTP_204_NO_CONTENT": 204}
MAX_HELPERS = 3


def _names(tree):
    """Local names with exactly one plain assignment, so `payload = {...}; return Response(payload)` is readable."""
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.AugAssign, ast.With)):
            continue
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            found.setdefault(node.targets[0].id, []).append(node.value)
    return {name: values[0] for name, values in found.items() if len(values) == 1}


def body_kinds(node, names, depth=0):
    if node is None or (isinstance(node, ast.Constant) and node.value is None):
        return {"empty"}
    if isinstance(node, (ast.List, ast.ListComp)):
        return {"array"}
    if isinstance(node, ast.Dict):
        if any(key is None for key in node.keys):
            return {"object"} if not node.keys[1:] else set()
        keys = {key.value for key in node.keys if isinstance(key, ast.Constant)}
        return {"page" if {"results", "count"} <= keys else "results" if "results" in keys else "object"}
    if isinstance(node, ast.IfExp):
        return body_kinds(node.body, names, depth) | body_kinds(node.orelse, names, depth)
    if isinstance(node, ast.Attribute) and node.attr == "data":
        return body_kinds(node.value, names, depth)
    if isinstance(node, ast.Name) and node.id in names and depth < 4:
        return body_kinds(names[node.id], names, depth + 1)
    if isinstance(node, ast.Call):
        name = ast.unparse(node.func).split(".")[-1]
        many = next((word.value for word in node.keywords if word.arg == "many"), None)
        if many is not None:
            return {"array"} if getattr(many, "value", None) is True else set()
        if name in ("list", "sorted"):
            return {"array"}
        if name.endswith("Serializer") or name == "get_serializer":
            return {"object"}
    return set()


def _status(call):
    node = next((word.value for word in call.keywords if word.arg == "status"), call.args[1] if len(call.args) > 1 else None)
    if node is None:
        return 200
    if isinstance(node, ast.Constant):
        return node.value
    return STATUS.get(getattr(node, "attr", ""))


def _target(view, function, name):
    if name.startswith("self.") and name.count(".") == 1:
        return getattr(view, name[5:], None)
    if name.startswith("super()."):
        name, order = name[8:], view.__mro__
        owner = next((index for index, base in enumerate(order) if inspect.unwrap(base.__dict__.get(name, len)) is function), None)
        return None if owner is None else next((base.__dict__[name] for base in order[owner + 1:] if name in base.__dict__), None)
    return inspect.unwrap(function).__globals__.get(name) if name.isidentifier() else None


def answer_kinds(view, function, depth=0):
    """Every kind of success body `function` returns that its code spells out."""
    function = inspect.unwrap(function)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError, SyntaxError):
        return set()
    names, kinds = _names(tree), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Return):
            continue
        value = names.get(node.value.id) if isinstance(node.value, ast.Name) else node.value
        if not isinstance(value, ast.Call):
            continue
        name = ast.unparse(value.func)
        if name == "Response":
            status = _status(value)
            if status in STATUS.values():
                data = value.args[0] if value.args else next((word.value for word in value.keywords if word.arg == "data"), None)
                kinds |= {"empty"} if status == 204 else body_kinds(data, names)
        elif name.endswith("get_paginated_response"):
            # `self.` uses the view's own paginator: with none, DRF's list handler answers the bare array.
            kinds |= {"page"} if not name.startswith("self.") or getattr(view, "pagination_class", None) else {"array"}
        elif depth < MAX_HELPERS:
            target = _target(view, function, name)
            if inspect.isfunction(target):
                kinds |= answer_kinds(view, target, depth + 1)
    return kinds
