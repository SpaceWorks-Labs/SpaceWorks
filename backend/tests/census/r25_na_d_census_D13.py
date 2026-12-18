"""Round 24, lane D (`r25d`): `public_stats_catalogue.source_available` line 108, reviewed N/A with a source-checked premise.

Line 108 reads `module_enabled(makerspace, "request_workflow")` for the loan widgets, and it only runs AFTER the try block that
calls `require_public_catalogue(makerspace)`: that call raises (and the `except (Http404, SurfaceOff)` returns False) unless
`loans.enabled` is on, because it ends with `require_feature(makerspace, "loans.enabled")` and also requires the
`public_inventory` module, an inventory-only module. `request_workflow` is an inventory-only CORE module, so its
`module_enabled` answer is `request_workflow in enabled_modules` (always true: a core module cannot be uninstalled) AND the
`loans.enabled` master (`inventory_master_allows`) AND deployment availability. By the time line 108 runs the master is on
and the module is present, so there is no tenant state in which this operand reads off while the line executes: the try block
already made the off outcome. Its observable behaviour (False when the master is off) is produced by that earlier line,
which is the `public_inventory` / `loans.enabled` read of the same reader and is proved through those keys. `premise_holds()`
re-derives every link from source on each run; if the try block stops requiring the master, the module stops being core or
inventory-only, or `module_enabled` stops consulting the master, the premise is false and the lane N/A test turns red.
"""
import ast

from tests.census.reader_keys_census_D13 import BACKEND

PATH = 'apps/makerspaces/public_stats_catalogue.py'
FUNCTION = 'source_available'
LINE = 108
KEY = 'request_workflow'
REASON = ('NA: the line runs only after `require_public_catalogue` (which requires the `loans.enabled` master and the '
          'inventory-only `public_inventory` module) passed; `request_workflow` is an inventory-only CORE module whose answer '
          'is that same master, so the operand cannot be off when the line executes (checked by premise_holds)')


def _tree(path):
    return ast.parse((BACKEND / path).read_text(encoding='utf-8'))


def _function(path, name):
    return next(n for n in ast.walk(_tree(path)) if isinstance(n, ast.FunctionDef) and n.name == name)


def _calls(node):
    return {(ast.unparse(c.func), tuple(ast.unparse(a) for a in c.args)) for c in ast.walk(node) if isinstance(c, ast.Call)}


def premise_holds():
    from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
    from apps.makerspaces.module_registry import core_module_keys
    if not {'request_workflow', 'public_inventory'} <= INVENTORY_ONLY_MODULES or 'request_workflow' not in core_module_keys():
        return False
    gate = _calls(_function('apps/makerspaces/public_site.py', 'require_public_catalogue'))
    if ('require_feature', ('makerspace', "'loans.enabled'")) not in gate or (
            'require_module_for_servable', ('makerspace', "'public_inventory'")) not in gate:
        return False
    master = ast.unparse(_function('apps/makerspaces/platform.py', 'inventory_master_allows'))
    enabled = ast.unparse(_function('apps/makerspaces/platform.py', 'module_enabled'))
    if "configuration_feature_enabled(makerspace, 'loans.enabled')" not in master or 'INVENTORY_ONLY_MODULES' not in master:
        return False
    if 'inventory_master_allows(makerspace, module_key)' not in enabled:
        return False
    source = _function(PATH, FUNCTION)
    attempt = next((n for n in ast.walk(source) if isinstance(n, ast.Try)
                    and ('require_public_catalogue', ('makerspace',)) in _calls(ast.Module(body=n.body, type_ignores=[]))), None)
    if attempt is None or attempt.end_lineno >= LINE:
        return False
    handler = attempt.handlers[0]
    if ast.unparse(handler.type) != '(Http404, SurfaceOff)' or ast.unparse(handler.body[0]) != 'return False':
        return False
    text = (BACKEND / PATH).read_text(encoding='utf-8').splitlines()[LINE - 1]
    return 'module_enabled(makerspace, "request_workflow")' in text


def na_proofs():
    return {(PATH, FUNCTION, KEY): REASON}
