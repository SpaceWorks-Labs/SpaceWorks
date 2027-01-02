"""Round 11: the `ReminderSource.module` / `.feature` vocabulary read by `reminder_sweeper._source_enabled` (decision 670).

The sweeper receives its sources from `reminder_registry.registered_sources()`: the production tuple (built from
`ReminderSource(...)` constructor calls only) or the module-level `REMINDER_SOURCES` override. The vocabulary is
therefore every constructor call's `module` (position 1) and `feature` (position 4 / keyword) argument, taken from
the source: a string literal, `None`, a `**name` spread of one literal dict in the same file, a subscript of a literal dict in the same file (`AREAS[area]["module"]`) or
a name bound by a comprehension over literal tuples (`for key, kind, feature in (...)`). Anything else (a starred
argument, a computed value, another constructor shape) returns None and re-opens the reader as unresolved.
The override is a test seam: no file under apps/ may assign `REMINDER_SOURCES` except the registry's own default.
"""
import ast

from tests.census.caller_keys_census_D13 import _sources
from tests.census.reader_keys_census_D13 import BACKEND

SWEEPER = 'apps/operations/reminder_sweeper.py'
REGISTRY = 'apps/operations/reminder_registry.py'
POSITION = {'module': 1, 'feature': 4}


def _dict_values(tree, name, entry):
    """{value of entry in each dict literal under `name`} for a module-level `name = {k: {entry: literal}}`."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == name for t in node.targets) \
                and isinstance(node.value, ast.Dict):
            values = set()
            for inner in node.value.values:
                if not isinstance(inner, ast.Dict):
                    return None
                found = [v for k, v in zip(inner.keys, inner.values) if isinstance(k, ast.Constant) and k.value == entry]
                if len(found) != 1 or not isinstance(found[0], ast.Constant) or not isinstance(found[0].value, str):
                    return None
                values.add(found[0].value)
            return values
    return None


def _comprehension_values(tree, call, name):
    """The strings bound to `name` by `for a, b, name in (literal tuples)` around `call`."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.GeneratorExp, ast.ListComp)) and any(c is call for c in ast.walk(node.elt)):
            for generator in node.generators:
                target, source = generator.target, generator.iter
                if isinstance(target, ast.Tuple) and isinstance(source, (ast.Tuple, ast.List)):
                    names = [getattr(t, 'id', None) for t in target.elts]
                    if name in names:
                        index = names.index(name)
                        rows = [row.elts[index] for row in source.elts if isinstance(row, ast.Tuple)]
                        if len(rows) == len(source.elts) and all(
                                isinstance(r, ast.Constant) and isinstance(r.value, str) for r in rows):
                            return {r.value for r in rows}
    return None


def _spread_dict(tree, name):
    """The one literal `{"k": literal}` assigned to `name` in the file (for a `**name` keyword), else None."""
    found = [n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict)
             and any(getattr(t, 'id', None) == name for t in n.targets)]
    if len(found) != 1 or any(not isinstance(k, ast.Constant) for k in found[0].keys):
        return None
    return found[0]


def _argument(call, kind, tree):
    position = POSITION[kind]
    named = [k.value for k in call.keywords if k.arg == kind]
    if any(isinstance(a, ast.Starred) for a in call.args):
        return 'unresolvable'
    for spread in (k for k in call.keywords if k.arg is None):
        table = _spread_dict(tree, spread.value.id) if isinstance(spread.value, ast.Name) else None
        if table is None:
            return 'unresolvable'
        named += [v for k, v in zip(table.keys, table.values) if k.value == kind]
    if len(call.args) > position:
        return call.args[position]
    return named[0] if len(named) == 1 else ast.Constant(value=None) if not named else 'unresolvable'


def _values(tree, call, kind):
    node = _argument(call, kind, tree)
    if node == 'unresolvable':
        return None
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else (set() if node.value is None else None)
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Subscript)
            and isinstance(node.value.value, ast.Name) and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)):
        return _dict_values(tree, node.value.value.id, node.slice.value)
    if isinstance(node, ast.Name):
        return _comprehension_values(tree, call, node.id)
    return None


def _assigns_override(path, tree):
    if path == REGISTRY:
        return False
    for node in ast.walk(tree):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
            node, (ast.AnnAssign, ast.AugAssign)) else []
        for target in targets:
            if (getattr(target, 'id', None) or getattr(target, 'attr', None)) == 'REMINDER_SOURCES':
                return True
    return False


def reminder_source_keys(kind):
    """Every module (kind 'module') or capability (kind 'feature') some ReminderSource constructor names."""
    keys = set()
    for path, source in _sources():
        relative = path.relative_to(BACKEND).as_posix()
        if 'ReminderSource' not in source and 'REMINDER_SOURCES' not in source:
            continue
        tree = ast.parse(source)
        if _assigns_override(relative, tree):
            return None
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and (getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)) \
                    == 'ReminderSource':
                values = _values(tree, node, kind)
                if values is None:
                    return None
                keys |= values
    registry = (BACKEND / REGISTRY).read_text(encoding='utf-8')
    if 'REMINDER_SOURCES: tuple[ReminderSource, ...] | None = None' not in registry:
        return None
    return keys or None
