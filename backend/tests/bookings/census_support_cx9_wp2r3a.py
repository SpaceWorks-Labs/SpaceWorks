"""Source-derived writer/caller census; no application imports or HTTP crawling.

Case builders remain explicit reviewed contracts. Discovery never learns an
expected response from the implementation's current HTTP answer.
"""
import ast
from functools import lru_cache
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


@lru_cache(maxsize=1)
def sources():
    result = {}
    for path in APPS.rglob("*.py"):
        if "migrations" in path.parts or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(APPS.parent).with_suffix("")
        module = ".".join(relative.parts)
        if module.endswith(".__init__"):
            module = module.removesuffix(".__init__")
        source = path.read_text(encoding="utf-8-sig")
        result[module] = (path, ast.parse(source))
    return result


def functions(tree):
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node.name, node
        elif isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield node.name + "." + child.name, child


def imports(module, tree, path):
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = module.split(".") if path.name == "__init__.py" else module.split(".")[:-1]
            prefix = ".".join(base[:len(base) - node.level + 1]) if node.level else ""
            target = ".".join(filter(None, (prefix, node.module)))
            for alias in node.names:
                if alias.name != "*":
                    aliases[alias.asname or alias.name] = target + "." + alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
    return aliases


@lru_cache(maxsize=1)
def graph():
    """Conservative import-aware call graph, including compatibility re-exports."""
    aliases, nodes = {}, {}
    for module, (path, tree) in sources().items():
        local = imports(module, tree, path)
        aliases.update({module + "." + name: target for name, target in local.items()})
        for name, node in functions(tree):
            nodes[module + "." + name] = (module, local, node)

    @lru_cache(maxsize=None)
    def canonical(symbol):
        seen = set()
        while symbol not in seen:
            seen.add(symbol)
            parts = symbol.split(".")
            replacement = next(((".".join(parts[:i]), aliases[".".join(parts[:i])])
                for i in range(len(parts), 0, -1) if ".".join(parts[:i]) in aliases), None)
            if replacement is None:
                break
            before, after = replacement
            symbol = after + symbol[len(before):]
        return symbol

    edges = {}
    for identity, (module, local, node) in nodes.items():
        targets = set()
        for call in (child for child in ast.walk(node) if isinstance(child, ast.Call)):
            name = dotted(call.func)
            if not name:
                continue
            first, *tail = name.split(".")
            symbol = ".".join((local.get(first, module + "." + first), *tail))
            targets.add(canonical(symbol))
        edges[identity] = targets
    return edges


def callers_of(target):
    reached = {target}
    while True:
        expanded = reached | {caller for caller, calls in graph().items() if calls & reached}
        if expanded == reached:
            return reached
        reached = expanded


@lru_cache(maxsize=None)
def routes_reaching(target):
    from django.urls import get_resolver
    from tests.modules.switch_matrix_helpers import _methods, _walk

    reached, result = callers_of(target), set()
    for template, entry in _walk(get_resolver().url_patterns):
        cls = getattr(entry.callback, "cls", None)
        if cls is None:
            continue
        for method in _methods(entry.callback):
            handler = getattr(cls, method.lower(), None)
            if handler is None:
                continue
            identity = handler.__module__ + "." + handler.__qualname__
            if identity in reached:
                result.add(("/" + template.lstrip("^"), method))
    return tuple(sorted(result))


@lru_cache(maxsize=None)
def writers_of(model):
    """Find constructors and manager creates, including tuple aliases from _models()."""
    result = set()
    for module, (_path, tree) in sources().items():
        aliases = {model}
        factory_indices = {}
        for name, node in functions(tree):
            for value in ast.walk(node):
                if isinstance(value, ast.Return) and isinstance(value.value, ast.Tuple):
                    for index, item in enumerate(value.value.elts):
                        if dotted(item) == model:
                            factory_indices[name] = index
        for name, node in functions(tree):
            local = set(aliases)
            for value in ast.walk(node):
                if isinstance(value, ast.Assign) and isinstance(value.value, ast.Call):
                    index = factory_indices.get(dotted(value.value.func))
                    if index is not None:
                        for target in value.targets:
                            if isinstance(target, ast.Tuple):
                                local.add(dotted(target.elts[index]))
            for call in (value for value in ast.walk(node) if isinstance(value, ast.Call)):
                symbol = dotted(call.func)
                if symbol in local or any(symbol == alias + ".objects.create" for alias in local):
                    result.add(module + "." + name)
    return result
