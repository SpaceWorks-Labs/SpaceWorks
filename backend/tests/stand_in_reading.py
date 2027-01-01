"""Reading for the stand-in guard: a file's imports and calls, and how the app calls its functions."""

import ast
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def module_name(path):
    parts = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports(nodes, path):
    """{local name: dotted target} of the import statements among ``nodes``."""
    found = {}
    package = module_name(path).split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                found[alias.asname or top] = alias.name if alias.asname else top
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            source = ".".join(base + ([node.module] if node.module else []))
            for alias in node.names:
                found[alias.asname or alias.name] = f"{source}.{alias.name}"
    return found


def chain(node):
    """``a.b.c`` as ["a", "b", "c"], else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else None


def sources(paths):
    """(path, bytes) of each file; read in parallel, as thousands of single opens take minutes on Windows."""
    with ThreadPoolExecutor(32) as pool:
        return list(zip(paths, pool.map(Path.read_bytes, paths)))


def import_nodes(nodes):
    return [node for node in nodes if isinstance(node, (ast.Import, ast.ImportFrom))]


def within(nodes, outer):
    return [node for node in nodes if outer.lineno <= node.lineno <= outer.end_lineno]


def app_calls():
    """{"module.attr": {(positional count, keyword names, where)}} as the app looks the function up.

    A patch of ``module.attr`` reaches a call that reads that very name at call time: a bare name of that
    module, ``module.attr``, or a ``from module import attr`` inside a function.
    """
    calls = defaultdict(set)
    paths = [path for folder in ("apps", "config") for path in sorted((ROOT / folder).rglob("*.py"))
             if "migrations" not in path.parts]
    for path, source in sources(paths):
        _read(ast.parse(source), path, calls)
    return calls


def _read(tree, path, calls):
    nodes = list(ast.walk(tree))  # outer before inner, so an inner function's import wins below
    here, top = module_name(path), imports(tree.body, path)
    imported = import_nodes(nodes)
    inside = [(node, imports(within(imported, node), path)) for node in nodes
              if isinstance(node, FUNCTIONS) and within(imported, node)]
    relative = path.relative_to(ROOT).as_posix()
    for call in nodes:
        if not isinstance(call, ast.Call):
            continue
        names = chain(call.func)
        if not names or any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            continue
        local = {}
        for function, found in inside:
            if function.lineno <= call.lineno <= function.end_lineno:
                local.update(found)
        if len(names) == 1:
            key = local.get(names[0], f"{here}.{names[0]}")
        else:
            head = local.get(names[0]) or top.get(names[0])
            if head is None:
                continue
            key = ".".join([head, *names[1:]])
        calls[key].add((len(call.args), tuple(sorted(k.arg for k in call.keywords)), f"{relative}:{call.lineno}"))


def sites(source, path):
    """(call node, imports in sight, scopes) of the calls on or around lines that say setattr or patch."""
    tree = ast.parse(source)
    marked = [n for n, line in enumerate(source.split(b"\n"), 1) if b"setattr" in line or b"patch" in line]
    imported = import_nodes(ast.walk(tree))

    def worth(node):
        if getattr(node, "lineno", None) is None:
            return True
        start = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        at = bisect_left(marked, start)
        return at < len(marked) and marked[at] <= node.end_lineno

    def visit(node, names, scopes):
        if isinstance(node, FUNCTIONS):
            names = {**names, **imports(within(imported, node), path)}
        if isinstance(node, (*FUNCTIONS, ast.Lambda)):
            scopes = [*scopes, node]
        if isinstance(node, ast.Call):
            yield node, names, scopes
        for child in ast.iter_child_nodes(node):
            if worth(child):
                yield from visit(child, names, scopes)

    yield from visit(tree, imports(tree.body, path), [tree])
