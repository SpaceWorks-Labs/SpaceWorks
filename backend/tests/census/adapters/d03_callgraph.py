"""Repo-wide call graph for D03 parameter proofs (CENSUS-D03-CLOSE round 2). Source-derived, no name guessing.

`callers(func, path)` returns every occurrence in apps/config that may refer to a module-level function and
whether each is a plain call. An occurrence is NOT attributed to another function unless imports prove it:

  Name `n`      refers to F when the file defines F, or imports `n` from F's module (or from a package that
                re-exports it with a plain `from .x import n`); any other file's `n` is another binding.
  Attribute `r.n`  refers to F when `r` is a module alias for F's module (or a barrel of it); `self`/`cls`
                receivers are instance attributes and never F; a plain-name receiver that no import in the file
                binds is an instance and never F (round 3, unless the file `reflects`); a receiver that is a call
                or subscript result is treated as possibly F.
  alias import, non-call use: `loose` -> the caller set is not closed.
  string constant equal to the name: `loose` only in a file that can resolve strings to functions (`reflects`:
  getattr/import_module/globals/... or sys.modules) or inside `__all__`; a plain "reserve" dict key or audit
  action in a file with no reflection reaches no function (round 3: this removed 19 false loose references
  from `quota.reserve` alone).
Methods and nested functions use the weaker repo-wide unique-name rule (`reference_index`).
"""
import ast
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import PurePosixPath

from tests.census.source_census_D03 import census, dotted


def module_key(path):
    key = path.removesuffix(".py").replace("/", ".")
    return key.removesuffix(".__init__")


@lru_cache(maxsize=1)
def file_imports():
    """path -> {local name: set of qualified names}, over every import anywhere in the file."""
    trees, _, _ = census()
    result = {}
    for path, tree in trees.items():
        package = list(PurePosixPath(path).parent.parts)
        table = defaultdict(set)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                prefix = package[:len(package) - node.level + 1] if node.level else []
                module = ".".join([*prefix, *([node.module] if node.module else [])])
                for alias in node.names:
                    table[alias.asname or alias.name].add(f"{module}.{alias.name}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    table[alias.asname or alias.name.split(".")[0]].add(alias.name if alias.asname else alias.name.split(".")[0])
        result[path] = dict(table)
    return result


@lru_cache(maxsize=1)
def barrels():
    """module key -> {name: qualified source} for plain `from x import name` re-exports (no alias)."""
    trees, _, _ = census()
    result = defaultdict(dict)
    for path, tree in trees.items():
        for name, targets in file_imports()[path].items():
            for target in targets:
                if target.rpartition(".")[2] == name:
                    result[module_key(path)][name] = target
    return result


IMPORTERS = {"import_module", "import_string", "__import__"}
ATTRIBUTE_READERS = {"getattr", "setattr", "hasattr", "delattr"}


def repo_module_names(tree):
    """Local names bound by an import of a repo module (apps/config or a relative import)."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.level or (node.module or "").split(".")[0] in {"apps", "config"}):
            names |= {a.asname or a.name for a in node.names}
        elif isinstance(node, ast.Import):
            names |= {(a.asname or a.name.split(".")[0]) for a in node.names if a.name.split(".")[0] in {"apps", "config"}}
    return names


def reflects(tree):
    """The file can turn a string into a repo function: `import_module/import_string/__import__`, `sys.modules`, or
    `getattr`-style access on something that is not a plain name/attribute chain or whose root is an imported repo
    module. `getattr(self|row|request|settings, name)` reaches an attribute of an instance, never a repo function."""
    modules = repo_module_names(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and n.attr == "modules" and isinstance(n.value, ast.Name) and n.value.id == "sys":
            return True
        if not isinstance(n, ast.Call):
            continue
        name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
        if name in IMPORTERS:
            return True
        if name in ATTRIBUTE_READERS and n.args:
            target = n.args[0]
            root = target
            while isinstance(root, ast.Attribute):
                root = root.value
            if not isinstance(root, ast.Name) or root.id in modules:
                return True
    return False


@lru_cache(maxsize=1)
def reflective_paths():
    trees, _, _ = census()
    return frozenset(path for path, tree in trees.items() if reflects(tree))


def in_dunder_all(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            return any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets)
    return False


@lru_cache(maxsize=1)
def occurrences():
    """name -> [(path, node, call_or_None)] for every function/method name defined repo-wide."""
    trees, _, _ = census()
    defs = Counter(n.name for t in trees.values() for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    found = defaultdict(list)
    for path, tree in trees.items():
        parents = {c: pr for pr in ast.walk(tree) for c in ast.iter_child_nodes(pr)}
        reflective = reflects(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in defs:
                if reflective or in_dunder_all(node, parents):
                    found[node.value].append((path, node, None))
            elif isinstance(node, (ast.Name, ast.Attribute)):
                name = node.id if isinstance(node, ast.Name) else node.attr
                if name in defs:
                    parent = parents.get(node)
                    plain = isinstance(parent, ast.Call) and parent.func is node and isinstance(node.ctx, ast.Load)
                    found[name].append((path, node, parent if plain else None))
            elif isinstance(node, ast.ImportFrom) or isinstance(node, ast.Import):
                for alias in node.names:
                    short = alias.name.split(".")[-1]
                    if alias.asname and short in defs:
                        found[short].append((path, node, None))
        del parents
    return defs, found


def refers_to(path, node, function_path, name):
    """Could `node` (an occurrence of `name` in `path`) be the module-level function at `function_path`?"""
    home = module_key(function_path)
    imported = file_imports()[path]
    if isinstance(node, (ast.Import, ast.ImportFrom, ast.Constant)):
        return True

    def points_home(qualified):
        return qualified == f"{home}.{name}" or barrels().get(qualified.rpartition(".")[0], {}).get(name) == f"{home}.{name}"

    if isinstance(node, ast.Name):
        return path == function_path or any(points_home(q) for q in imported.get(node.id, ()))
    root = dotted(node.value).split(".")[0].split("(")[0]
    if root in {"self", "cls", "super"}:
        return False
    qualified = imported.get(root)
    if qualified is None:
        # A function is reached as `r.name(...)` only when `r` is a module object. A plain-name receiver that no
        # import in this file binds is an instance (parameter/local), unless the file turns strings into modules.
        root = node.value
        while isinstance(root, ast.Attribute):
            root = root.value
        return not isinstance(root, ast.Name) or path in reflective_paths()
    full = {q + dotted(node.value)[len(root):] for q in qualified}
    if any(q == home or barrels().get(q, {}).get(name) == f"{home}.{name}" for q in full):
        return True
    return not all(f"{q.replace('.', '/')}.py" in census()[0] or f"{q.replace('.', '/')}/__init__.py" in census()[0]
                   for q in full)  # a receiver that is not a repo module may still be a re-bound alias


def callers(func, function_path):
    """(plain calls, other possible references) for a module-level function."""
    _, found = occurrences()
    calls, loose = [], 0
    for path, node, call in found.get(func.name, ()):
        if node is func or not refers_to(path, node, function_path, func.name):
            continue
        if call is None:
            loose += 1
        else:
            calls.append((path, call))
    return calls, loose
