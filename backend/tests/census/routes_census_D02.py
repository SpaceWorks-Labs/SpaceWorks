"""Join D02 contracts to actual mounts, retaining aliases and optional URLconfs."""
import ast
import inspect
import textwrap
from dataclasses import dataclass
from functools import lru_cache

from tests.census.source_census_D02 import dotted, index, WRITES


def runtime_signals(source, callback, cls, action):
    """Supplement AST with runtime serializer fields and DRF function wrappers."""
    owner = cls or inspect.unwrap(callback)
    identity = owner.__module__ + "." + owner.__qualname__
    signals = source.signals(identity, action)
    serializer = getattr(cls, "serializer_class", None)
    fields = getattr(serializer, "_declared_fields", {})
    if {"operation_id", "idempotency_key", "client_command_id"} & set(fields):
        signals.add("runtime:serializer-key")
    handler = inspect.unwrap(getattr(cls, action, callback))
    seen = set()
    while inspect.isfunction(handler) and id(handler) not in seen:
        seen.add(id(handler))
        closed = inspect.getclosurevars(handler).nonlocals
        wrapped = closed.get("func")
        if not inspect.isfunction(wrapped):
            break
        handler = inspect.unwrap(wrapped)
    if source.handler(identity, action)[1] is None and inspect.isfunction(handler):
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(handler)))
        except (OSError, TypeError, SyntaxError):
            if identity.startswith("apps."):
                signals.add("unresolved:runtime-handler")
        else:
            signals |= source.request_signals(handler.__module__, tree)
    return identity, signals


def literal(source, module, node, seen=()):
    """Resolve URL prefixes expressed as constants, concatenation or f-strings."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        target = source.resolve(module, node.id)
        if target in source.symbols and target not in seen:
            return literal(source, source.module_for(target), source.symbols[target], (*seen, target))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        parts = [literal(source, module, node.left, seen), literal(source, module, node.right, seen)]
        return "".join(parts) if None not in parts else None
    if isinstance(node, ast.JoinedStr):
        parts = [literal(source, module, part.value if isinstance(part, ast.FormattedValue) else part, seen)
                 for part in node.values]
        return "".join(parts) if None not in parts else None
    return None


def action_methods(source, owner):
    """Viewset methods, including @action custom verbs, come from the class AST."""
    standard = {"create": "post", "update": "put", "partial_update": "patch", "destroy": "delete"}
    found = []
    for key in source.bases(owner):
        for node in source.symbols[key].body:
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name in standard:
                found.append((standard[node.name], node.name))
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or dotted(decorator.func).rsplit(".", 1)[-1] != "action":
                    continue
                for kw in decorator.keywords:
                    if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                        found.extend((part.value.lower(), node.name) for part in kw.value.elts
                                     if isinstance(part, ast.Constant) and part.value.lower() in WRITES)
    return sorted(set(found))


def allowed_methods(source, owner):
    """The nearest literal DRF method restriction also applies to inherited handlers."""
    for key in source.bases(owner):
        for node in source.symbols[key].body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "http_method_names" for target in node.targets):
                # A dynamic restriction is unresolved, never grounds to discard a verb.
                if isinstance(node.value, (ast.List, ast.Tuple)) and all(
                        isinstance(value, ast.Constant) and isinstance(value.value, str) for value in node.value.elts):
                    return {value.value.lower() for value in node.value.elts}
                return WRITES
    return WRITES


def router_declarations(source, module, call):
    if not (isinstance(call.func, ast.Attribute) and call.func.attr == "register" and len(call.args) >= 2):
        return []
    owner = source.resolve(module, dotted(call.args[1]))
    if not isinstance(source.symbols.get(owner), ast.ClassDef):
        return []
    template = literal(source, module, call.args[0]) or "<dynamic-template>"
    return [Mount(template, "<router-action:" + action + ">", owner, verb, tuple(sorted(signals)))
            for verb, action in action_methods(source, owner)
            if (signals := source.signals(owner, action))]


@dataclass(frozen=True)
class Mount:
    template: str
    name: str
    owner: str
    method: str
    signals: tuple

    @property
    def key(self):
        return self.owner + ":" + self.method.upper()

    @property
    def identity(self):
        return self.template, self.name, self.key


@lru_cache(maxsize=1)
def declarations():
    """AST complements the live resolver: dormant/default-off mounts cannot disappear.

    Templates here are local URLconf fragments. They are not passed to HTTP clients;
    only the live resolver supplies full paths and namespace-qualified route names.
    """
    source, found = index(), []
    for module, tree in source.trees.items():
        for call in ast.walk(tree):
            if isinstance(call, ast.Call):
                found.extend(router_declarations(source, module, call))
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id in {"path", "re_path"} and len(call.args) >= 2):
                continue
            pattern, target = call.args[:2]
            template = literal(source, module, pattern)
            as_view = isinstance(target, ast.Call) and isinstance(target.func, ast.Attribute) and target.func.attr == "as_view"
            owner = source.resolve(module, dotted(target.func.value) if as_view else dotted(target))
            node = source.symbols.get(owner)
            if not isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                continue
            name = next((kw.value.value for kw in call.keywords if kw.arg == "name"
                         and isinstance(kw.value, ast.Constant)), "<unnamed>")
            methods = {verb: verb for verb in ("post", "put", "patch", "delete")
                       if isinstance(node, ast.FunctionDef) or source.handler(owner, verb)[1] is not None}
            if as_view and target.args and isinstance(target.args[0], ast.Dict):
                methods = {verb.value: action.value for verb, action in zip(target.args[0].keys, target.args[0].values)
                           if isinstance(verb, ast.Constant) and isinstance(action, ast.Constant) and verb.value in WRITES}
            if isinstance(node, ast.ClassDef):
                methods = {verb: action for verb, action in methods.items() if verb in allowed_methods(source, owner)}
            for method, action in sorted(methods.items()):
                signals = source.signals(owner, action)
                if "webhook" in ((template or "") + owner).lower():
                    signals.add("webhook-candidate")
                if signals:
                    found.append(Mount(template or "<dynamic-template>", name, owner, method, tuple(sorted(signals))))
    return tuple(sorted(set(found), key=lambda row: row.identity))


@lru_cache(maxsize=1)
def mounted():
    """Resolver/DRF router census, once per process, without making an HTTP request."""
    from django.urls import URLPattern, URLResolver, get_resolver

    source, found = index(), []

    def walk(patterns, prefix="", namespace=""):
        for entry in patterns:
            template = prefix + str(entry.pattern)
            if isinstance(entry, URLResolver):
                child = namespace + (entry.namespace + ":" if entry.namespace else "")
                walk(entry.url_patterns, template, child)
                continue
            if not isinstance(entry, URLPattern):
                continue
            callback = entry.callback
            cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            owner = cls or inspect.unwrap(callback)
            identity = owner.__module__ + "." + owner.__qualname__
            actions = getattr(callback, "actions", None)
            if actions is not None:
                methods = {verb: action for verb, action in actions.items() if verb in WRITES}
            elif cls is not None:
                methods = {verb: verb for verb in cls.http_method_names if verb in WRITES and hasattr(cls, verb)}
            else:
                # Function endpoints with any contract are conservative write candidates.
                methods = {verb: verb for verb in ("post", "put", "patch", "delete")}
            for verb, action in methods.items():
                identity, signals = runtime_signals(source, callback, cls, action)
                if "webhook" in (template + identity).lower():
                    signals.add("webhook-candidate")
                if signals:
                    found.append(Mount(template, namespace + (entry.name or "<unnamed>"), identity,
                                       verb, tuple(sorted(signals))))

    walk(get_resolver().url_patterns)
    return tuple(found)
