"""Host-side duplicate-key check for the D04 time census (no Django, no imports of the case files).

``registry_census_D04`` refuses a CASES key registered by more than one case group, but only at collection time inside
the Docker test run. This script derives every CASES key STATICALLY from the same files the registry loads (the
``CASES as ...`` imports in ``registry_census_D04.py`` plus every ``round11_*_census_D04.py`` shard) and prints the
keys that appear in more than one file. Exit status is 1 when there are duplicates, 0 otherwise.

Run:  python backend/tests/census/check_d04_duplicates.py [census_dir]

Key forms recognised (all build ``"apps/<module path>.py::<name>"``, see ``scenarios_census_D04.key``):
  * a literal string of that shape;
  * ``key("mod.path", "name")`` where each argument is a literal or a name bound by an enclosing comprehension /
    ``for`` over a literal (or a module-level literal table);
  * the ``calls`` table of ``composite(...)`` / ``composite_beat(...)`` is a credit reference, not a registration;
  * module constants bound by tuple unpacking (``_F, _B = "mod.a", "mod.b"``, then ``key(_B, "name")``);
  * ``Entry("mod.path", "name", ...)`` (``adapters/d04_probes``);
  * ``PREFIX + "<rest>"`` concatenation used as a dict key / ``CASES[...]`` index that resolves (through module-level names)
    to a literal of that shape (as a credit REFERENCE, e.g. an r15b table's target column, it is not a registered key);
  * a call to a module-level helper whose body builds the key (``_case(module, name, ...)``, also
    ``_case(name, exercise, module=_FS)`` and ``key(_E + module, name)``): its parameters are bound to the call's
    resolved arguments and defaults, so the keys registered through local ``_case(...)`` tables are collected too;
  * rows of a table passed to ``register(...)`` (``ad_common_census_D04.register``): ``(module, name, witness, ...)``.
Anything not statically resolvable is skipped, so this is a floor, not a replacement for the registry assertion.
"""
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

SHAPE = re.compile(r"^apps/[\w/]+\.py::[\w.]+$")


class _Unknown:
    pass


UNK = _Unknown()


def make_key(module, name):
    if isinstance(module, str) and isinstance(name, str):
        return "apps/" + module.replace(".", "/") + ".py::" + name
    return None


class Deriver:
    def __init__(self, tree):
        self.tree = tree
        self.assigned = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.assigned[target.id] = node.value
                    elif (isinstance(target, (ast.Tuple, ast.List)) and isinstance(node.value, (ast.Tuple, ast.List))
                          and len(target.elts) == len(node.value.elts)
                          and not any(isinstance(e, ast.Starred) for e in target.elts + node.value.elts)):
                        # ``_F, _B = "mod.a", "mod.b"`` (the r15a shape): each name is bound to its own element.
                        for name, value in zip(target.elts, node.value.elts):
                            if isinstance(name, ast.Name):
                                self.assigned[name.id] = value
        self.keys = set()
        self.helpers = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef) and any(self.is_key_call(n) for n in ast.walk(node))
        }

    @staticmethod
    def is_key_call(node):
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("key", "Entry") and len(node.args) >= 2)

    def resolve(self, node, env, depth=0):
        if depth > 8:
            return UNK
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            if node.id in self.assigned:
                return self.resolve(self.assigned[node.id], env, depth + 1)
            return UNK
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.resolve(node.left, env, depth + 1), self.resolve(node.right, env, depth + 1)
            return left + right if isinstance(left, str) and isinstance(right, str) else UNK
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return tuple(UNK if isinstance(e, ast.Starred) else self.resolve(e, env, depth + 1) for e in node.elts)
        if isinstance(node, ast.Dict):
            return {self.resolve(k, env, depth + 1): UNK for k in node.keys if k is not None}
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "items"
                and not node.args):
            base = self.resolve(node.func.value, env, depth + 1)
            if isinstance(base, dict):
                return tuple((k, UNK) for k in base)
        return UNK

    def bind(self, target, value, env):
        if isinstance(target, ast.Name):
            env[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            if not isinstance(value, tuple):
                for inner in target.elts:
                    self.bind(inner.value if isinstance(inner, ast.Starred) else inner, UNK, env)
                return
            star = next((i for i, e in enumerate(target.elts) if isinstance(e, ast.Starred)), None)
            for i, inner in enumerate(target.elts):
                if isinstance(inner, ast.Starred):
                    self.bind(inner.value, UNK, env)
                elif star is not None and i > star:
                    self.bind(inner, UNK, env)
                else:
                    self.bind(inner, value[i] if i < len(value) else UNK, env)

    def expand(self, generators, env):
        """Yield one env per iteration of the (nested) generators; an unresolvable iterable binds its target to UNK once."""
        if not generators:
            yield env
            return
        head, rest = generators[0], generators[1:]
        items = self.resolve(head.iter, env)
        if not isinstance(items, tuple):
            inner = dict(env)
            self.bind(head.target, UNK, inner)
            yield from self.expand(rest, inner)
            return
        for item in items:
            inner = dict(env)
            self.bind(head.target, item, inner)
            yield from self.expand(rest, inner)

    def row_keys(self, table, env):
        rows = self.resolve(table, env)
        if isinstance(rows, tuple):
            for row in rows:
                if isinstance(row, tuple) and len(row) >= 3:
                    found = make_key(row[0], row[1])
                    if found:
                        self.keys.add(found)

    def helper_env(self, func, node, env):
        """Bind a module-level helper's parameters (defaults, then the call's positional/keyword args) to resolved values."""
        args = func.args
        params = [a.arg for a in args.posonlyargs + args.args]
        bound = dict.fromkeys(params + [a.arg for a in args.kwonlyargs], UNK)
        for name, default in zip(reversed(params), reversed(args.defaults)):
            bound[name] = self.resolve(default, {})
        for name, default in zip([a.arg for a in args.kwonlyargs], args.kw_defaults):
            if default is not None:
                bound[name] = self.resolve(default, {})
        for name, arg in zip(params, node.args):
            bound[name] = UNK if isinstance(arg, ast.Starred) else self.resolve(arg, env)
        for keyword in node.keywords:
            if keyword.arg in bound:
                bound[keyword.arg] = self.resolve(keyword.value, env)
        return bound

    def helper_call(self, func, node, env):
        """A local ``_case(module, name, ...)``-style table helper: derive the keys its body builds for THIS call's arguments."""
        bound = self.helper_env(func, node, env)
        for inner in ast.walk(func):
            if self.is_key_call(inner):
                found = make_key(self.resolve(inner.args[0], bound), self.resolve(inner.args[1], bound))
                if found:
                    self.keys.add(found)

    def call(self, node, env):
        name = node.func.id if isinstance(node.func, ast.Name) else None
        if name in self.helpers:
            self.helper_call(self.helpers[name], node, env)
        if name in ("key", "Entry") and len(node.args) >= 2:
            found = make_key(self.resolve(node.args[0], env), self.resolve(node.args[1], env))
            if found:
                self.keys.add(found)
        elif name == "register" and len(node.args) == 1:
            self.row_keys(node.args[0], env)

    def visit(self, node, env):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and SHAPE.match(node.value):
                self.keys.add(node.value)
            return
        # ``_PREFIX + "mod.py::name"`` built by concatenation counts only where it IS a registered key (a dict key or a
        # ``CASES[...]`` subscript), never as a credit reference (r15b tables name their TARGET operation the same way).
        indexed = [node.slice] if isinstance(node, ast.Subscript) else [k for k in node.keys if k is not None] if isinstance(node, ast.Dict) else []
        for index in indexed:
            joined = self.resolve(index, env) if isinstance(index, ast.BinOp) else None
            if isinstance(joined, str) and SHAPE.match(joined):
                self.keys.add(joined)
        if isinstance(node, ast.Call):
            self.call(node, env)
            skipped = self.reference_args(node)
            if skipped:
                self.visit(node.func, env)
                for child in [a for a in node.args if a not in skipped] + [k.value for k in node.keywords if k.value not in skipped]:
                    self.visit(child, env)
                return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for inner in self.expand(node.generators, env):
                if isinstance(node, ast.DictComp):
                    self.visit(node.key, inner)
                    self.visit(node.value, inner)
                else:
                    self.visit(node.elt, inner)
            self.visit_conditions(node, env)
            return
        if isinstance(node, ast.For):
            for inner in self.expand([node], env):
                for child in node.body:
                    self.visit(child, inner)
            return
        for child in ast.iter_child_nodes(node):
            self.visit(child, env)

    @staticmethod
    def reference_args(node):
        """The ``calls`` table of ``composite(key, calls, ...)`` / ``composite_beat(task, key, calls, ...)`` names the callees whose
        proofs it credits (``(module, attr, census_key)``): those literals are references, never registered keys."""
        name = node.func.id if isinstance(node.func, ast.Name) else None
        position = {"composite": 1, "composite_beat": 2}.get(name)
        if position is None:
            return []
        found = [k.value for k in node.keywords if k.arg == "calls"]
        if len(node.args) > position:
            found.append(node.args[position])
        return found

    def visit_conditions(self, node, env):
        for generator in node.generators:
            self.visit(generator.iter, env)

    def derive(self):
        self.visit(self.tree, {})
        return self.keys


def case_files(root):
    """The files whose CASES the registry loads: its ``CASES as ...`` imports plus the round11 shard glob."""
    registry = ast.parse((root / "registry_census_D04.py").read_text(encoding="utf-8"))
    files = []
    for node in registry.body:
        if (isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("tests.census.")
                and node.module.endswith("_census_D04") and any(a.name == "CASES" for a in node.names)):
            files.append(root / (node.module.rsplit(".", 1)[-1] + ".py"))
    files += sorted(root.glob("round11_*_census_D04.py"))
    return list(dict.fromkeys(files))


def duplicates(root):
    owners = defaultdict(list)
    for path in case_files(root):
        for found in Deriver(ast.parse(path.read_text(encoding="utf-8"))).derive():
            owners[found].append(path.name)
    return {found: names for found, names in sorted(owners.items()) if len(names) > 1}


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    files = case_files(root)
    found = duplicates(root)
    for operation, names in found.items():
        print(f"DUPLICATE {operation}: {', '.join(names)}")
    print(f"{len(files)} case files scanned, {len(found)} duplicate key(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
