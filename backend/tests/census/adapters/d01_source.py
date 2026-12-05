"""Conservative input discovery through view methods and request-taking helpers.

Only input constructors (data=...) enroll serializers. Passing an output
serializer to a response/pagination helper does not make it an input contract.
Unresolved request forwarding remains a gap, including dynamically chosen calls.
"""
import ast
import importlib
import inspect
import textwrap
from functools import lru_cache


@lru_cache(maxsize=None)
def source(function):
    return ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(function))))


def namespace_for(function, tree, view_cls=None):
    namespace = dict(function.__globals__)
    namespace.update(self=view_cls, cls=view_cls, __function__=function)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or any(item.name == "*" for item in node.names):
            continue
        module = "." * node.level + (node.module or "")
        try:
            imported = importlib.import_module(module, function.__globals__.get("__package__"))
        except (ImportError, AttributeError):
            continue  # The unresolved forwarding diagnostic remains below.
        for item in node.names:
            namespace[item.asname or item.name] = getattr(imported, item.name, None)
    return namespace


def reference(node, namespace):
    if isinstance(node, ast.Name):
        return namespace.get(node.id)
    if isinstance(node, ast.Attribute):
        return getattr(reference(node.value, namespace), node.attr, None)
    return None


def aliases_for(tree, initial):
    aliases = set(initial)
    while True:
        extra = {ast.unparse(target) for node in ast.walk(tree)
                 if isinstance(node, ast.Assign) and ast.unparse(node.value) in aliases
                 for target in node.targets} - aliases
        if not extra:
            return aliases
        aliases.update(extra)


def helper_call(node, namespace):
    helper = reference(node.func, namespace)
    if (helper is None and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call)
            and not node.func.value.args and not node.func.value.keywords
            and ast.unparse(node.func.value) != "super()"):
        # `Class().method(request)` (wave 696): a no-argument constructor only supplies the receiver, so the
        # callee is the class's own method; its body is then inspected like any helper (the receiver is
        # stripped below, as for `Class.method(...)`).
        owner = reference(node.func.value.func, namespace)
        if isinstance(owner, type):
            helper = getattr(owner, node.func.attr, None)
    if (helper is None and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call)
            and ast.unparse(node.func.value) == "super()"):
        view_cls, function = namespace.get("self"), namespace["__function__"]
        for owner in getattr(view_cls, "__mro__", ()):
            declared = owner.__dict__.get(function.__name__)
            if declared is not None and inspect.unwrap(declared) is inspect.unwrap(function):
                helper = getattr(super(owner, view_cls), node.func.attr, None)
                break
    if not inspect.isfunction(helper) and not inspect.ismethod(helper):
        return None
    helper = inspect.unwrap(helper)
    parameters = list(inspect.signature(helper).parameters)
    # getattr(Class, method) returns an unbound function; the call already has
    # its receiver (self/cls), so bind only the actual wire arguments.
    if isinstance(node.func, ast.Attribute) and parameters[:1] in (["self"], ["cls"]):
        parameters = parameters[1:]
    arguments = dict(zip(parameters, node.args))
    arguments.update({item.arg: item.value for item in node.keywords if item.arg is not None})
    return helper, arguments


@lru_cache(maxsize=None)
def request_reads(handler, *, request_parameter=True, view_cls=None):
    handler = inspect.unwrap(handler)
    parameters = list(inspect.signature(handler).parameters)
    names = {"self.request"}
    if request_parameter:
        names.add(next((name for name in parameters if name not in {"self", "cls"}), "request"))
    pending = [(handler, frozenset(names))]
    seen, reads = set(), set()
    while pending:
        function, initial = pending.pop()
        if (function, initial) in seen:
            continue
        seen.add((function, initial))
        try:
            tree = source(function)
            namespace = namespace_for(function, tree, view_cls)
        except (OSError, TypeError):
            reads.add("uninspectable request helper")
            continue
        aliases = aliases_for(tree, initial | {"self.request"})
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and ast.unparse(node.value) in aliases
                    and node.attr in {"data", "body", "POST", "GET", "FILES", "query_params", "read"}):
                reads.add(node.attr)
            if not isinstance(node, ast.Call):
                continue
            if (isinstance(node.func, ast.Name) and node.func.id == "getattr" and len(node.args) > 1
                    and ast.unparse(node.args[0]) in aliases):
                key = node.args[1]
                if isinstance(key, ast.Constant) and key.value in {"data", "body", "POST", "GET", "FILES", "query_params"}:
                    reads.add(key.value)
                elif not isinstance(key, ast.Constant):
                    reads.add("dynamic request attribute")
                continue
            arguments = [*node.args, *(item.value for item in node.keywords)]
            forwarded = any(ast.unparse(arg) in aliases for arg in arguments)
            bound = helper_call(node, namespace)
            # App view helpers can consume self.request without an explicit
            # request argument. Do not traverse unrelated model/service methods.
            implicit = (isinstance(node.func, ast.Attribute)
                        and ast.unparse(node.func.value) in {"self", "cls", "super()"}
                        and bound is not None and (bound[0].__module__.startswith("apps.")
                                                   or bound[0].__module__ == getattr(view_cls, "__module__", None)))
            if not forwarded and not implicit:
                continue
            # Standard DRF delegation forwards server-owned *args/**kwargs.
            # Other mapping expansions cannot establish a bodyless contract.
            unknown_expansion = any(item.arg is None and not (
                isinstance(item.value, ast.Name) and item.value.id == "kwargs"
                and "kwargs" in inspect.signature(function).parameters
                and not any(isinstance(change, ast.Assign) and any(
                    ast.unparse(target).startswith("kwargs") for target in change.targets)
                    for change in ast.walk(tree))) for item in node.keywords)
            hooks = None if bound is not None or unknown_expansion else permission_hooks(node, function, view_cls)
            if hooks is not None:
                pending.extend(hooks)
                continue
            if bound is None or unknown_expansion:
                reads.add("unresolved request forwarding: " + ast.unparse(node.func))
                continue
            helper, mapped = bound
            names = frozenset(name for name, value in mapped.items() if ast.unparse(value) in aliases)
            pending.append((helper, names))
    return frozenset(reads)


def permission_hooks(node, function, view_cls):
    """DRF's check_(object_)permissions loop: `permission.has_*(request, ...)`.

    The loop variable is each configured permission class, so resolve exactly
    those classes. App-defined hooks are inspected like any helper; DRF's own
    BasePermission hooks read no body. A composed (&, |, ~) or non-class entry
    stays an unresolved forward.
    """
    if (view_cls is None or not function.__module__.startswith("rest_framework.")
            or not isinstance(node.func, ast.Attribute) or ast.unparse(node.func.value) != "permission"
            or node.func.attr not in {"has_permission", "has_object_permission"}):
        return None
    from rest_framework.views import APIView
    if getattr(view_cls, "get_permissions", None) is not APIView.get_permissions:
        # Review R1 finding 8: DRF loops over self.get_permissions(); an override
        # may return other (body-reading) classes, so it stays unresolved.
        return None
    hooks = []
    for kind in getattr(view_cls, "permission_classes", ()):
        if not isinstance(kind, type):
            return None
        hook = inspect.unwrap(getattr(kind, node.func.attr))
        if hook.__module__.startswith("rest_framework."):
            continue
        parameters = [name for name in inspect.signature(hook).parameters if name not in {"self", "cls"}]
        hooks.append((hook, frozenset(parameters[:1])))
    return hooks


def handler_serializers(operation):
    from rest_framework import serializers

    cls = getattr(operation.callback, "cls", None)
    if cls is None:
        return ()
    action = getattr(operation.callback, "actions", {}).get(operation.method.lower(), operation.method.lower())
    pending = [(inspect.unwrap(getattr(cls, action)), ())]
    seen, found = set(), set()
    while pending:
        function, bindings = pending.pop()
        if (function, bindings) in seen:
            continue
        seen.add((function, bindings))
        tree = source(function)
        namespace = {**namespace_for(function, tree, cls), **dict(bindings)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if any(item.arg == "data" for item in node.keywords):
                candidate = reference(node.func, namespace)
                if isinstance(candidate, type) and issubclass(candidate, serializers.BaseSerializer):
                    found.add(candidate)
            bound = helper_call(node, namespace)
            if bound is None:
                continue
            helper, arguments = bound
            if not (helper.__module__.startswith("apps.") or helper.__module__ == cls.__module__):
                continue
            mapped = {name: reference(value, namespace) for name, value in arguments.items()}
            # Follow request helpers as well as serializer-class forwarding.
            # Only resolvable class bindings are propagated into their namespace.
            bindings = tuple(sorted((name, value) for name, value in mapped.items() if isinstance(value, type)))
            if bindings or any("request" in ast.unparse(value) for value in arguments.values()):
                pending.append((helper, bindings))
    return tuple(sorted(found, key=lambda value: value.__module__ + "." + value.__qualname__))
