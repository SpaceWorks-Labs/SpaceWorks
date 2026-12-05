"""Round 23 (lane C, `r25c`): reviewed N/A rows, each re-derived from source by `premise_holds()` on every run.

1. `apps/organizations/public_catalog.py` (`linked_spaces_for` l16 / l18, `public_events_for` l34) test
   `module_available(key)` (deployment availability of the owning app, which takes ONLY the key and answers
   `runtime_active`) next to `public_surface_available(key)` (edition). Neither takes a makerspace, so toggling a tenant's
   module can never change what these lines read; the tenant side of the same catalogue is the stored
   `enabled_modules__contains` query term, which is not a switch read site.
2. `apps/warranty/access.py::enforce` line 79 reads `require_module(..., module)` where `module` comes from
   `action_and_module_for_warranty`. That helper answers `machine_service` only for a warranty with no asset; `enforce`
   returns before it for every machine warranty, and the table's CheckConstraint `warranty_exactly_one_host` allows a row
   to carry exactly one of asset / machine. A warranty without an asset therefore always has a machine and never reaches
   line 79, so the `machine_service` key can never be read there (the `staff_admin` key is proved by `r25c_warranty_enforce`).
"""
import ast

from tests.census.reader_keys_census_D13 import BACKEND

HELPERS = 'apps/makerspaces/module_registry_helpers.py'
CATALOG = 'apps/organizations/public_catalog.py'
ORG_ROWS = (
    (CATALOG, 'linked_spaces_for', 16, ('bookings', 'events', 'machines', 'membership')),
    (CATALOG, 'linked_spaces_for', 18, ('public_inventory',)),
    (CATALOG, 'public_events_for', 34, ('events',)),
)
WARRANTY = 'apps/warranty/access.py'
MODEL = 'apps/warranty/models.py'
ORG_REASON = ('NA: the line reads `module_available(key)` / `public_surface_available(key)`, deployment and edition '
              'availability that take no makerspace and are independent of the tenant switch (checked by premise_holds)')
WARRANTY_REASON = ('NA: `machine_service` is answered only for a warranty with no asset; `enforce` returns first for every '
                   'machine warranty and the model allows exactly one host, so line 79 never reads it (checked by premise_holds)')


def _function(path, name):
    tree = ast.parse((BACKEND / path).read_text(encoding='utf-8'))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


def _calls(path, function, line):
    node = _function(path, function)
    return sorted({ast.unparse(c.func) for c in ast.walk(node)
                   if isinstance(c, ast.Call) and c.lineno <= line <= (c.end_lineno or c.lineno)})


def _availability_holds():
    helper = _function(HELPERS, 'module_available')
    body = helper.body[1:] if ast.get_docstring(helper) is not None else helper.body
    text = ' ; '.join(ast.unparse(statement) for statement in body)
    names = {n.id for st in body for n in ast.walk(st) if isinstance(n, ast.Name)} | {n.attr for st in body for n in ast.walk(st) if isinstance(n, ast.Attribute)}
    if [a.arg for a in helper.args.args] != ['key'] or names & {'module_enabled', 'enabled_modules', 'feature_enabled', 'makerspace', 'space'}:
        return False
    if 'runtime_active(definition.app_label)' not in text:
        return False
    for path, function, line, _ in ORG_ROWS:
        calls = _calls(path, function, line)
        if 'module_available' not in calls or {c for c in calls if 'enabled' in c or c.startswith('require')}:
            return False
    return True


def _warranty_holds():
    helper = ast.unparse(_function(WARRANTY, 'action_and_module_for_warranty'))
    enforce = _function(WARRANTY, 'enforce')
    first = enforce.body[0]
    machine_branch = (isinstance(first, ast.If) and ast.unparse(first.test) == 'warranty.machine_id'
                      and isinstance(first.body[-1], ast.Return))
    uses_helper = 'action, module = action_and_module_for_warranty(warranty)' in ast.unparse(enforce)
    model = (BACKEND / MODEL).read_text(encoding='utf-8')
    constraint = ('warranty_exactly_one_host' in model and 'models.Q(asset__isnull=False, machine__isnull=True)' in model
                  and 'models.Q(asset__isnull=True, machine__isnull=False)' in model)
    return (machine_branch and uses_helper and constraint and 'if warranty.asset_id:' in helper
            and helper.count('machine_service') == 1 and helper.index('staff_admin') < helper.index('machine_service'))


def premise_holds():
    return _availability_holds() and _warranty_holds()


def na_proofs():
    proofs = {(path, function, key): ORG_REASON for path, function, _, keys in ORG_ROWS for key in keys}
    proofs[(WARRANTY, 'enforce', 'machine_service')] = WARRANTY_REASON
    return proofs
