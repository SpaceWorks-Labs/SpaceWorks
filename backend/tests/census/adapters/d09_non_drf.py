"""Code-derived Django method contracts (581), independent of DRF input schemas.

All four write methods are enumerated, even on GET-only decorators/classes.
Unsupported forms/protocols stay exact-key gaps. A login redirect is never used
as input proof. Constant responses must be structurally independent of input.
"""
import ast
import inspect
import re
import textwrap
from dataclasses import dataclass
from functools import lru_cache

from django.urls import get_resolver, resolve
from django.views import View
from django.http import HttpResponse

from tests.census.input_inventory_census_D09 import Operation, WRITE_METHODS, walk


@dataclass(frozen=True)
class MethodContract:
    status: int
    body: bytes
    content_type: str
    allow: str = ""


@lru_cache(maxsize=1)
def non_drf_operations():
    found = []
    for path, callback, name in walk(get_resolver().url_patterns):
        if hasattr(callback, "cls"):
            continue
        owner = getattr(callback, "view_class", None) or inspect.unwrap(callback)
        key = owner.__module__ + "." + owner.__qualname__
        found.extend(Operation(path, method, key, callback, name) for method in sorted(WRITE_METHODS))
    assert len({op.key for op in found}) == len(found)
    return tuple(sorted(found, key=lambda op: op.key))


def constant_response(callback):
    if inspect.unwrap(callback) is not callback or not inspect.isfunction(callback):
        return None  # Do not look through authentication, CSRF or other wrappers.
    tree = ast.parse(textwrap.dedent(inspect.getsource(callback)))
    function = tree.body[0]
    statements = list(function.body)
    if statements and isinstance(statements[0], ast.Expr) and isinstance(statements[0].value, ast.Constant):
        statements.pop(0)  # A docstring is not input consumption.
    if len(statements) != 1 or not isinstance(statements[0], ast.Return):
        return None
    call = statements[0].value
    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
            or callback.__globals__.get(call.func.id) is not HttpResponse
            or len(call.args) != 1 or not isinstance(call.args[0], ast.Constant)
            or not isinstance(call.args[0].value, str)):
        return None
    options = {item.arg: item.value.value for item in call.keywords if isinstance(item.value, ast.Constant)}
    if set(options) != {item.arg for item in call.keywords} or set(options) - {"content_type", "status"}:
        return None
    return MethodContract(options.get("status", 200), call.args[0].value.encode("utf-8"),
                          options.get("content_type", "text/html; charset=utf-8"))


def method_contract(operation):
    callback = operation.callback
    constant = constant_response(callback)
    if constant is not None:
        return constant
    closed = inspect.getclosurevars(callback).nonlocals if inspect.isfunction(callback) else {}
    allowed = closed.get("request_method_list")
    # The OUTERMOST require_http_methods wrapper refuses before the inner view.
    if isinstance(allowed, (tuple, list)) and operation.method not in allowed:
        return MethodContract(405, b"", "text/html; charset=utf-8", ", ".join(allowed))
    cls = getattr(callback, "view_class", None)
    if cls is not None and cls.dispatch is View.dispatch:
        view = cls(**getattr(callback, "view_initkwargs", {}))
        if hasattr(view, "get") and not hasattr(view, "head"):
            view.head = view.get
        if not hasattr(view, operation.method.lower()):
            allowed = [name.upper() for name in view.http_method_names if hasattr(view, name)]
            return MethodContract(405, b"", "text/html; charset=utf-8", ", ".join(allowed))
    return None


def method_path(operation):
    # Refused methods never dereference these converter samples as object IDs.
    samples = {"int": "1", "uuid": "00000000-0000-0000-0000-000000000009",
               "str": "d09", "slug": "d09", "path": "d09"}
    path = re.sub(r"<(?:(\w+):)?(\w+)>", lambda m: samples[m[1] or "str"], operation.path)
    assert not any(token in path for token in ("(?", "^", "$")), (operation.key, "Regex protocol path needed")
    match = resolve(path)
    assert (match.func, match.view_name) == (operation.callback, operation.name), operation.key
    return path
