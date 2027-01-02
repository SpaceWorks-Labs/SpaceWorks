"""Conservative app-call inspection, including renamed selector arguments."""
import ast
import inspect
import textwrap
from functools import lru_cache


@lru_cache(maxsize=None)
def source(function):
    function = inspect.unwrap(function)
    return ast.parse(textwrap.dedent(inspect.getsource(function)))


def helper_for(node, function, view_cls=None, namespace=None):
    namespace = function.__globals__ if namespace is None else namespace
    if isinstance(node, ast.Name):
        result = namespace.get(node.id)
    elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        owner = namespace.get(node.value.id)
        if node.value.id in {"self", "cls"}:
            owner = view_cls or namespace.get(function.__qualname__.split(".")[0])
        result = getattr(owner, node.attr, None)
    elif (view_cls is not None and isinstance(node, ast.Attribute) and isinstance(node.value, ast.Call)
          and isinstance(node.value.func, ast.Name) and node.value.func.id == "super"):
        owner = function.__globals__.get(function.__qualname__.split(".")[0])
        if owner not in view_cls.__mro__:
            return None
        result = getattr(super(owner, view_cls), node.attr, None)
    else:
        return None
    result = inspect.unwrap(result) if callable(result) else result
    return result if inspect.isfunction(result) and result.__module__.startswith("apps.") else None


def uses(node, names, view_cls=None):
    if isinstance(node, ast.Name):
        return node.id in names
    def kwargs(value):
        return ((isinstance(value, ast.Name) and value.id == "kwargs") or
                (isinstance(value, ast.Attribute) and value.attr == "kwargs" and
                 isinstance(value.value, ast.Name) and value.value.id in {"self", "cls"}))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and kwargs(node.func.value)
            and node.func.attr == "get" and node.args and isinstance(node.args[0], ast.Constant)):
        return node.args[0].value in names
    if isinstance(node, ast.Subscript) and kwargs(node.value):
        key = node.slice
        if isinstance(key, ast.Constant):
            return key.value in names
        if view_cls is not None and isinstance(key, ast.Attribute) and isinstance(key.value, ast.Name):
            if key.value.id in {"self", "cls"}:
                return getattr(view_cls, key.attr, None) in names
    return False


UNKNOWN = object()


def static_value(node, namespace):
    """Finite lookup tables/class constants only; never execute app functions."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return namespace.get(node.id, UNKNOWN)
    if isinstance(node, ast.IfExp):
        # `Model if self.flag else Other`: only a statically known class/initkwarg
        # flag selects a branch; anything else stays unknown.
        test = static_value(node.test, namespace)
        if test is UNKNOWN or not isinstance(test, (bool, type(None), int, str)):
            return UNKNOWN
        return static_value(node.body if test else node.orelse, namespace)
    if isinstance(node, ast.Attribute):
        parent = static_value(node.value, namespace)
        return getattr(parent, node.attr, UNKNOWN) if parent is not UNKNOWN else UNKNOWN
    if isinstance(node, (ast.Tuple, ast.List)):
        values = tuple(static_value(item, namespace) for item in node.elts)
        return UNKNOWN if any(item is UNKNOWN for item in values) else values
    if isinstance(node, ast.Dict):
        pairs = [(static_value(key, namespace), static_value(item, namespace))
                 for key, item in zip(node.keys, node.values) if key is not None]
        if len(pairs) == len(node.keys) and all(key is not UNKNOWN and item is not UNKNOWN for key, item in pairs):
            return dict(pairs)
    if isinstance(node, ast.Subscript):
        owner, key = static_value(node.value, namespace), static_value(node.slice, namespace)
        if isinstance(owner, (dict, tuple)) and key is not UNKNOWN:
            try:
                return owner[key]
            except (KeyError, IndexError, TypeError):
                pass
    return UNKNOWN


def bind_static_assignments(tree, namespace):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        known = static_value(node.value, namespace)
        if known is UNKNOWN:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                namespace[target.id] = known
            elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(known, tuple) and len(target.elts) == len(known):
                namespace.update({name.id: item for name, item in zip(target.elts, known) if isinstance(name, ast.Name)})


def walk_selector(handler, selector, view_cls=None):
    """Yield (function, tree, namespace, assignments, names) along the selector's data flow.

    Follows app helpers that receive the selector (positionally, by keyword or
    via **kwargs), carrying statically known class/literal arguments.
    """
    pending, seen = [(inspect.unwrap(handler), frozenset({selector}), ())], set()
    while pending:
        function, initial, model_arguments = pending.pop()
        if (function, initial, model_arguments) in seen:
            continue
        seen.add((function, initial, model_arguments))
        tree = source(function)
        # Function-local `from .x import helper` statements are real call targets
        # (certificates/judging services import lazily to avoid cycles).
        namespace = {**function.__globals__, **local_imports(function, tree),
                     **dict(model_arguments), "self": view_cls, "cls": view_cls}
        bind_static_assignments(tree, namespace)
        assignments = {target.id: node.value for node in ast.walk(tree)
                       if isinstance(node, ast.Assign) for target in node.targets if isinstance(target, ast.Name)}
        names = set(initial)
        while True:
            extra = {name for name, value in assignments.items() if uses(value, names, view_cls)} - names
            if not extra:
                break
            names.update(extra)
        yield function, tree, namespace, assignments, frozenset(names)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            helper = helper_for(node.func, function, view_cls, namespace)
            if helper is None:
                continue
            parameters = list(inspect.signature(helper).parameters)
            if isinstance(node.func, ast.Attribute):
                if (isinstance(node.func.value, ast.Call) or (isinstance(node.func.value, ast.Name)
                        and node.func.value.id in {"self", "cls"})) and parameters[:1] in (["self"], ["cls"]):
                    parameters = parameters[1:]
            arguments = list(zip(parameters, node.args)) + [(keyword.arg, keyword.value)
                        for keyword in node.keywords if keyword.arg is not None]
            mapped = {name for name, value in arguments if uses(value, names, view_cls)}
            if any(keyword.arg is None and isinstance(keyword.value, ast.Name)
                   and keyword.value.id == "kwargs" for keyword in node.keywords):
                mapped.update(initial)
            if mapped:
                models = {}
                for name, value in arguments:
                    candidate = static_value(value, namespace)
                    if ((inspect.isclass(candidate) and hasattr(candidate, "_meta"))
                            or isinstance(candidate, (str, int, bool, type(None)))):
                        models[name] = candidate
                pending.append((helper, frozenset(mapped), tuple(sorted(models.items()))))


@lru_cache(maxsize=None)
def selector_models(handler, selector, view_cls=None):
    from tests.census.adapters.d07_models import model_reference

    found = set()
    for _function, tree, namespace, assignments, names in walk_selector(handler, selector, view_cls):
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and any(
                    keyword.arg in {"pk", "id"} and uses(keyword.value, names, view_cls) for keyword in node.keywords):
                model = model_reference(node, namespace, assignments)
                if model is not None:
                    found.add(model)
    return frozenset(found)


def local_imports(function, tree):
    """Resolve `from module import name` statements inside the function body."""
    import importlib
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or any(item.name == "*" for item in node.names):
            continue
        try:
            module = importlib.import_module("." * node.level + (node.module or ""),
                                             function.__globals__.get("__package__"))
        except (ImportError, TypeError):
            continue
        for item in node.names:
            value = getattr(module, item.name, None)
            if value is None:
                try:
                    value = importlib.import_module(module.__name__ + "." + item.name)
                except ImportError:
                    continue
            found[item.asname or item.name] = value
    return found


@lru_cache(maxsize=None)
def configured_view(cls, initkwargs):
    """The mounted view's class attributes after as_view(**initkwargs).

    `AssetDownloadView.as_view(staff=True)` changes which branch a class flag
    selects; a subclass carrying exactly those attributes is the static fact.
    """
    return type(cls.__name__, (cls,), dict(initkwargs)) if initkwargs else cls


def mounted_view(operation):
    initkwargs = getattr(operation.callback, "initkwargs", None) or {}
    try:
        return configured_view(operation.cls, tuple(sorted(initkwargs.items())))
    except TypeError:  # unhashable initkwargs: keep the plain class
        return operation.cls


def consumes_body(handler, view_cls=None):
    from tests.census.adapters.d07_body import consumes_body as discover
    return discover(handler, view_cls)
