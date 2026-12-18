"""Round 21 (lane A, `r25`): `module_available` reads, reviewed N/A with a source-checked premise.

`space_pack_prepare.prepare` (line 71, key = `spec.module`) and `website_visibility.adapters` (line 53, key =
`adapter.module`) test `module_available(key)`. That function takes ONLY the module key (no makerspace) and answers
`runtime_active(<owning app>)`: whether the deployment still ships the app (tombstoning, `separability`). It is documented
as orthogonal to per-makerspace enablement, so toggling a tenant's module or feature can never change what these two lines
read. `premise_holds()` re-derives that from source on every run; if `module_available` ever takes a makerspace, reads
`enabled_modules` / `module_enabled`, or either line starts reading a tenant switch, the premise is false and the lane N/A
test turns red, which re-opens the obligation.
"""
import ast

from tests.census.reader_keys_census_D13 import BACKEND

HELPERS = 'apps/makerspaces/module_registry_helpers.py'
PREPARE = ('apps/makerspaces/space_pack_prepare.py', 'prepare', 71, ('bookings', 'email', 'notifications', 'public_inventory', 'request_workflow'))
ADAPTERS = ('apps/makerspaces/website_visibility.py', 'adapters', 53, ('bookings', 'events'))
REASON = ('NA: the line reads `module_available(key)`, deployment availability of the owning app (`runtime_active`), which takes '
          'no makerspace and is independent of the tenant switch (checked by premise_holds)')


def _function(path, name):
    tree = ast.parse((BACKEND / path).read_text(encoding='utf-8'))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


def _line_calls(path, function, line):
    node = _function(path, function)
    return sorted({ast.unparse(c.func) for c in ast.walk(node) if isinstance(c, ast.Call) and c.lineno <= line <= (c.end_lineno or c.lineno)})


def premise_holds():
    helper = _function(HELPERS, 'module_available')
    body = helper.body[1:] if ast.get_docstring(helper) is not None else helper.body
    text = ' ; '.join(ast.unparse(statement) for statement in body)
    names = {n.id for st in body for n in ast.walk(st) if isinstance(n, ast.Name)} | {n.attr for st in body for n in ast.walk(st) if isinstance(n, ast.Attribute)}
    if [a.arg for a in helper.args.args] != ['key'] or names & {'module_enabled', 'enabled_modules', 'feature_enabled', 'makerspace', 'space'}:
        return False
    if 'runtime_active(definition.app_label)' not in text:
        return False
    for path, function, line, _ in (PREPARE, ADAPTERS):
        calls = _line_calls(path, function, line)
        if 'module_available' not in calls or {c for c in calls if 'enabled' in c or c.startswith('require')}:
            return False
    return True


def na_proofs():
    return {(path, function, key): REASON for path, function, _, keys in (PREPARE, ADAPTERS) for key in keys}
