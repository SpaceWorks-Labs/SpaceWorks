"""Resolver and source-derived device operations; never import or execute a writer to discover it."""
import ast
import inspect
import json
from functools import lru_cache
from importlib.util import resolve_name
from pathlib import Path
from textwrap import dedent
from uuid import UUID

from django.apps import apps
from django.urls import URLResolver, reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.devices import urls
from tests.devices.helpers import signed_headers

APPS = Path(__file__).resolve().parents[2] / "apps"
SENTINEL = UUID("81a3f823-98d0-451e-bceb-ec23de673179")


def _routes(patterns, prefix=""):
    found = {}
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            found.update(_routes(pattern.url_patterns, prefix + str(pattern.pattern)))
            continue
        view = pattern.callback.view_class
        converters = pattern.pattern.converters
        for method in view.http_method_names:
            if method not in {"head", "options"} and hasattr(view, method):
                found[("devices:" + pattern.name, method.upper())] = (view, converters)
    return found


ROUTES = _routes(urls.urlpatterns)


def target(operation, **overrides):
    _, converters = ROUTES[operation]
    values = {name: SENTINEL if converter.regex == "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
              else 1 if converter.regex == "[0-9]+" else "census" for name, converter in converters.items()}
    values.update({name: value for name, value in overrides.items() if name in converters})
    return reverse(operation[0], kwargs=values)


def signed(case, operation, body=None, *, url=None, headers=None):
    url = url or target(operation)
    raw = b"" if operation[1] == "GET" else json.dumps(body or {}, separators=(",", ":")).encode()
    proof = signed_headers(case["device"].pk, case["device"].key_version, case["sim"].private,
                           target=url, method=operation[1], body=raw)
    if headers is not None:
        proof = headers(proof)
    return APIClient().generic(operation[1], url, raw, content_type="application/json", **proof)


def rows(*, nonces=False):
    models = [model for model in apps.get_app_config("devices").get_models()
              if nonces or model._meta.model_name != "devicerequestnonce"]
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in (*models, AuditLog)}


def _aliases(tree, module):
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                aliases[item.asname or item.name.split(".")[0]] = item.name if item.asname else item.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = resolve_name("." * node.level + base, module.rpartition(".")[0])
            for item in node.names:
                aliases[item.asname or item.name] = base + "." + item.name
    return aliases


@lru_cache(maxsize=None)
def source(module):
    path = APPS.parent.joinpath(*module.split(".")).with_suffix(".py")
    if not path.is_file():
        return None, {}, {}
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    functions = {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return tree, _aliases(tree, module), functions


def _name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    return ""


def callees(node, module):
    _, aliases, functions = source(module)
    for call in (item for item in ast.walk(node) if isinstance(item, ast.Call)):
        name = _name(call.func)
        first, _, suffix = name.partition(".")
        if first in aliases:
            qualified = aliases[first] + ("." + suffix if suffix else "")
        elif first in functions:
            qualified = module + "." + name
        else:
            continue
        # Non-snapshot constant enqueue calls (jog, indicate, diagnostics) cannot consume a snapshot slot.
        if qualified == "apps.devices.services_adapter_commands.enqueue":
            command = next((kw.value for kw in call.keywords if kw.arg == "command"), None)
            command = call.args[3] if command is None and len(call.args) > 3 else command
            if isinstance(command, ast.Constant) and command.value != "snapshot":
                continue
        if qualified.startswith("apps.devices."):
            yield qualified


def reaches(operation, destination):
    view = ROUTES[operation][0]
    handler = getattr(view, operation[1].lower())
    pending = list(callees(ast.parse(dedent(inspect.getsource(handler))), handler.__module__))
    visited = set()
    while pending:
        name = pending.pop()
        if name == destination:
            return True
        if name in visited:
            continue
        visited.add(name)
        module, _, function = name.rpartition(".")
        _, _, functions = source(module)
        if function in functions:
            pending.extend(callees(functions[function], module))
    return False


def writers(models):
    """Census direct ORM admissions, including internal rollups and non-snapshot command creators."""
    found = {}
    for path in APPS.rglob("*.py"):
        content = "" if "migrations" in path.parts else path.read_text(encoding="utf-8-sig")
        if not any(name in content for name in models):
            continue
        module = "apps." + ".".join(path.relative_to(APPS).with_suffix("").parts)
        tree, aliases, _ = source(module)
        for function in (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)):
            for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
                parts = _name(call.func).split(".")
                if len(parts) != 3 or parts[1] != "objects" or parts[2] not in {
                        "create", "bulk_create", "get_or_create", "update_or_create"}:
                    continue
                model = aliases.get(parts[0], parts[0]).rsplit(".", 1)[-1]
                if model in models:
                    assert module + "." + function.name not in found, "Multiple creator sites need distinct census cases"
                    found[module + "." + function.name] = (model, call)
    return found


def sample(schema):
    """Smallest valid body from a live contract; enums/UUIDs/required fields are never guessed from HTTP results."""
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type", "object")
    if kind == "object":
        return {key: sample(schema["properties"][key]) for key in schema.get("required", ())}
    if kind == "array":
        return [sample(schema["items"]) for _ in range(schema.get("minItems", 0))]
    if kind == "string":
        if schema.get("format") == "uuid":
            return str(SENTINEL)
        return "a" * max(1, schema.get("minLength", 0))
    if kind in {"number", "integer"}:
        return schema.get("minimum", 0)
    if kind == "boolean":
        return False
    raise AssertionError(("Unhandled schema type needs a census case", schema))


def adapter_body(operation):
    """Read the handler's actual _doc request binding rather than maintain another route/body registry."""
    from apps.devices.openapi_adapter import REQUESTS
    handler = getattr(ROUTES[operation][0], operation[1].lower())
    tree = ast.parse(dedent(inspect.getsource(handler)))
    decorator = next((node for node in tree.body[0].decorator_list
                      if isinstance(node, ast.Call) and _name(node.func) in ("_doc", "_report_doc")), None)
    key = None
    if decorator:
        request = next((kw.value for kw in decorator.keywords if kw.arg == "request"), None)
        request = decorator.args[1] if request is None and len(decorator.args) > 1 else request
        key = ast.literal_eval(request) if request is not None else None
    body = sample(REQUESTS[key]["application/json"]) if key else {}
    if key == "artifact":
        body.update(kind="thumbnail", content_type="image/jpeg")
    elif key == "recording":
        body["content_type"] = "video/webm"
    return body


AUTH_FAILURES = ("missing", "malformed_id", "bad_signature", "wrong_method", "old_key", "revoked")


def prove_signed_refusals(operations, failure):
    from apps.devices.models import Device
    from apps.ed25519 import encode_key
    from tests.modules.switch_matrix_object_helpers import response_pair
    from tests.parity_0120.adapter_api.adapter_case import adapter_case
    case = adapter_case("r3b-identity")
    device = case["device"]
    if failure == "revoked":
        response = case["client"].post(reverse("devices:admin-device-revoke", args=[device.pk]))
        assert response_pair(response) == (200, None)
        device.refresh_from_db()
        assert device.status == Device.Status.REVOKED
    before = rows(nonces=True)
    for operation in operations:
        def mutate(proof):
            if failure == "missing":
                return {"REQUEST_URI": proof["REQUEST_URI"]}
            if failure == "malformed_id":
                return {**proof, "HTTP_X_DEVICE_ID": "not-a-uuid"}
            if failure == "bad_signature":
                return {**proof, "HTTP_X_DEVICE_SIGNATURE": encode_key(bytes(64))}
            if failure == "old_key":
                return {**proof, "HTTP_X_DEVICE_KEY_VERSION": str(device.key_version + 1)}
            if failure == "wrong_method":
                return signed_headers(device.pk, device.key_version, case["sim"].private,
                    target=target(operation), body=b"" if operation[1] == "GET" else b"{}",
                    method="POST" if operation[1] == "GET" else "GET")
            assert failure == "revoked"
            return proof
        response = signed(case, operation, headers=mutate)
        assert response_pair(response) == (401, "not_authenticated" if failure == "missing"
                                            else "authentication_failed"), (operation, response.data)
        assert response["WWW-Authenticate"] == "SpaceWorks-Device-v1"
    assert rows(nonces=True) == before
