"""Final integration: the `queue_views._require_action` module read, resolved from source.

`_require_action(user, action, makerspace_id, module="request_workflow")` reads `require_module(space, module)`. The
vocabulary is the signature default plus whatever its callers pass. A caller that passes nothing takes the default;
the three issue/return callers pass `handover_surface_module(self.request)`, whose answer is the values of
`HANDOVER_SURFACE_MODULE_KEYS`. Any other argument (or a second module calling the helper) returns None, which
re-opens the read as an unresolved expression.
"""
import ast

from tests.census.caller_keys_census_D13 import _sources
from tests.census.discovery_census_D13 import _tree
from tests.census.reader_keys_census_D13 import BACKEND

QUEUE = 'apps/hardware_requests/queue_views.py'
HELPERS = 'apps/hardware_requests/view_helpers.py'
SURFACE_CALL = 'handover_surface_module(self.request)'


def _declared_default(definition):
    args = definition.args.args
    defaults = dict(zip([a.arg for a in args[len(args) - len(definition.args.defaults):]], definition.args.defaults))
    node = defaults.get('module')
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _surface_values():
    """The module keys `handover_surface_module` can return, or None when its body is no longer the pinned lookup."""
    tree = _tree(BACKEND / HELPERS)
    function = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'handover_surface_module'), None)
    if function is None or ast.unparse(function.body[-1]) != 'return HANDOVER_SURFACE_MODULE_KEYS[surface]':
        return None
    from tests.census.registry_readers_census_D13 import dictionary_values
    return dictionary_values(HELPERS, 'HANDOVER_SURFACE_MODULE_KEYS')


def active_loan_modules():
    tree = _tree(BACKEND / QUEUE)
    view = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ActiveLoansView")
    reader = next(node for node in view.body if isinstance(node, ast.FunctionDef) and node.name == "get_queryset")
    assignments = [node for node in ast.walk(reader) if isinstance(node, ast.Name)
                   and node.id == "module" and isinstance(node.ctx, ast.Store)]
    if len(assignments) == 1 and any(ast.unparse(node) == f"module = {SURFACE_CALL}" for node in reader.body):
        return _surface_values()
    return None


def require_action_modules():
    """Module keys `_require_action` can hand to `require_module`, or None when a caller leaves the reviewed forms."""
    tree = _tree(BACKEND / QUEUE)
    definition = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_require_action'), None)
    default = None if definition is None else _declared_default(definition)
    surface = _surface_values()
    if default is None or surface is None:
        return None
    for path, source in _sources():
        if path != BACKEND / QUEUE and '_require_action' in source:
            return None  # another module reaches the helper: not reviewed
    values, callers = {default}, 0
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == '_require_action'):
            continue
        callers += 1
        supplied = next((k.value for k in call.keywords if k.arg == 'module'), call.args[3] if len(call.args) > 3 else None)
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            return None
        if supplied is None:
            continue
        if ast.unparse(supplied) != SURFACE_CALL:
            return None
        values |= surface
    return values if callers else None
