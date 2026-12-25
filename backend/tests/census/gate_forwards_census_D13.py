"""Shared gates whose switch key reaches them through a forwarding or higher-order caller (2026-12-25).

The literal-caller reader refuses a call that forwards its own parameter, so each of these reads went unresolved
after the code moved. Each is resolved here through the forwarded-caller closure, which follows a forward to the
forwarder's own callers. A call through a variable is invisible to that closure, so every use of these gates as a
VALUE (not called) is found too: the one reviewed value use is credited exactly, any other re-opens the reader.

- `admin_api/permissions.gate_local_space(..., module)`: the categories list and create (f45b43960, 2d4979959)
  moved their `require_module(..., "public_inventory")` reads into this gate. `module` is read only in the
  `module is None` else arms, so a None caller (the archive request) reads nothing; the others pass literals.
- `payments/l5_gates.finance_space(..., feature)`: `space_finance` (b25aba025) forwards its own `feature` default.
- `payments/donations/gates.staff_space(..., key)`: `sponsor_money_space` (6b47ab8c4, d9426790a) forwards `key`, and
  `views_sponsors._row` takes either gate as its `gate` value and calls it once with the literal `SPONSORS`.
"""
import ast
from functools import lru_cache

from tests.census.caller_keys_census_D13 import _sources
from tests.census.creator_sites_census_D01 import _imports, _target
from tests.census.discovery_census_D13 import _literal, imported_constants
from tests.census.dynamic_channels_census_D13 import NO_MATCH
from tests.census.forward_keys_census_D13 import forwarded_callers
from tests.census.reader_keys_census_D13 import BACKEND

DON = 'apps.payments.donations.gates'
L5 = 'apps.payments.l5_gates'
PERMISSIONS = 'apps.admin_api.permissions'
# (path, function, kind, expression) -> (closure target, functions whose value uses are checked)
GATES = {
    ('apps/admin_api/permissions.py', 'gate_local_space', 'module', 'module'):
        ((PERMISSIONS, 'gate_local_space', 'module'), ('gate_local_space',)),
    ('apps/payments/l5_gates.py', 'finance_space', 'feature', 'feature'):
        ((L5, 'finance_space', 'feature'), ('finance_space', 'space_finance')),
    ('apps/payments/donations/gates.py', 'staff_space', 'feature', 'key'):
        ((DON, 'staff_space', 'key'), ('staff_space', 'sponsor_money_space')),
}
SPONSOR_VIEWS = 'apps/payments/donations/views_sponsors.py'
SPONSOR_GATE_CALL = 'gate(request.user, makerspace_id, SPONSORS, record=record)'


@lru_cache(maxsize=None)
def value_uses(module, functions):
    """[(path, line, how)] for every use of `module.function` that is not the function of a call."""
    uses = []
    for path, source in _sources():
        if not any(name in source for name in functions):
            continue
        owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        tree = ast.parse(source)
        names = _imports(tree, owner, path.name == '__init__.py')
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Name, ast.Attribute)) or isinstance(getattr(node, 'ctx', None), ast.Store):
                continue
            target = _target(node, names, owner, ())
            if target is None or target[0] != module or target[1] not in functions:
                continue
            parent = parents.get(node)
            if isinstance(parent, ast.Call) and parent.func is node:
                continue
            keyword = parent.arg if isinstance(parent, ast.keyword) else None
            call = parents.get(parent) if keyword else None
            how = ('keyword', keyword, ast.unparse(call.func)) if isinstance(call, ast.Call) else (
                'default' if isinstance(parent, ast.arguments) else type(parent).__name__)
            uses.append((path.relative_to(BACKEND).as_posix(), node.lineno, how))
    return tuple(uses)


def _sponsor_row_keys(uses):
    """The keys `_row` hands its `gate`, when every value use is `_row`'s gate (default or keyword); else None."""
    if any(path != SPONSOR_VIEWS or how not in ('default', ('keyword', 'gate', '_row')) for path, _, how in uses):
        return None
    tree = ast.parse((BACKEND / SPONSOR_VIEWS).read_text(encoding='utf-8'))
    row = next((node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == '_row'), None)
    if row is None or 'gate' not in [a.arg for a in row.args.kwonlyargs]:
        return None
    if any(isinstance(n, ast.Name) and n.id == 'gate' and isinstance(n.ctx, ast.Store) for n in ast.walk(row)):
        return None
    calls = [ast.unparse(n) for n in ast.walk(row) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'gate']
    if calls != [SPONSOR_GATE_CALL]:
        return None
    value = _literal(ast.Name('SPONSORS', ast.Load()), imported_constants(BACKEND / SPONSOR_VIEWS))
    return {value} if isinstance(value, str) else None


def gate_forward_keys(path, function, kind, expression, closures):
    entry = closures.get((path, function, kind, expression))
    if entry:
        return forwarded_callers(*entry)
    if (path, function, kind, expression) not in GATES:
        return NO_MATCH
    target, functions = GATES[(path, function, kind, expression)]
    keys = forwarded_callers(*target)
    uses = value_uses(target[0], functions)
    if keys is None or not uses:
        return keys
    extra = _sponsor_row_keys(uses) if target[0] == DON else None
    return None if extra is None else keys | extra
