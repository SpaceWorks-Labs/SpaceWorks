"""Round 8: the dynamic gate readers, each resolved to its concrete key set (decisions 686, 755).

Every branch derives its vocabulary from the product source (caller literals, registry constants, returns),
never from a typed list. A caller that stops being literal, or a registry that gains a non-literal value,
makes the branch return None, which re-opens the reader as an unresolved expression.
"""
import ast
import re
from pathlib import Path

from tests.census.caller_keys_census_D13 import _sources
from tests.census.discovery_census_D13 import _tree, imported_constants
from tests.census.creator_sites_census_D01 import _imports, _target
from tests.census.forward_keys_census_D13 import _scan, forwarded_callers
from tests.census.reader_keys_census_D13 import BACKEND
from tests.census.dynamic_channels_census_D13 import (  # noqa: F401 - re-exported
    NO_MATCH, addressed_channels, channel_family, chat_view_channels, messaging_channels,
)

L5 = 'apps.payments.l5_gates'
DON = 'apps.payments.donations.gates'
AREAS_FILE = 'apps/maintenance/repairs/areas.py'
# (path, function, kind, expression) -> (module, function, keyword) answered by the forwarded-caller closure.
CLOSURES = {
    ('apps/payments/l5_gates.py', 'action_space', 'feature', 'feature'): (L5, 'action_space', 'feature'),
    ('apps/payments/l5_gates.py', 'require_capability', 'feature', 'key'): (L5, 'require_capability', 'key'),
    ('apps/payments/donations/gates.py', 'require_feature', 'feature', 'key'): (DON, 'require_feature', 'key'),
    ('apps/payments/donations/gates.py', 'require_fundraising_locked', 'feature', 'key'):
        (DON, 'require_fundraising_locked', 'key'),
    ('apps/card_designs/authority.py', 'space_for.module_guard', 'module', 'module'):
        ('apps.card_designs.authority', 'space_for', 'module'),
    ('apps/machines/views_materials.py', 'managed_space.modules', 'feature', 'feature'):
        ('apps.machines.views_materials', 'managed_space', 'feature'),
}


def unreachable_helper(path, function):
    """Nothing calls the private helper: no use in its own module, no import or attribute use elsewhere.

    A same-named function another module defines and calls locally is a different function."""
    module = '.'.join(Path(path).with_suffix('').parts)
    for other, source in _sources():
        if function not in source:
            continue
        own = other.relative_to(BACKEND).as_posix() == path
        for node in ast.walk(ast.parse(source)):
            if own and isinstance(node, (ast.Name, ast.Attribute)) and getattr(node, 'id', getattr(node, 'attr', None)) == function:
                return False
            if isinstance(node, ast.Attribute) and node.attr == function:
                return False
            if isinstance(node, ast.ImportFrom) and node.module == module and any(a.name == function for a in node.names):
                return False
    return True


def call_pattern(function):
    return r'\b' + re.escape(function) + r'\('


FAMILY_GATES = {'apps.integrations.recipients_selection', 'apps.integrations.recipients'}


def _forwards_family(path, line):
    """The call at `line` hands a notification FAMILY to recipients_selection.feature_available.

    A family name is not a capability: the switch it maps to is read inside feature_available (its `part`
    operand, resolved by family_gate_parts), so this call site reads no switch of its own."""
    if line is None:
        return False
    tree = _tree(BACKEND / path)
    module = '.'.join(Path(path).with_suffix('').parts)
    names = _imports(tree, module, False)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and n.lineno == line
             and (getattr(n.func, 'attr', None) or getattr(n.func, 'id', None)) == 'feature_available']
    return bool(calls) and all((_target(c.func, names, module, ()) or (None,))[0] in FAMILY_GATES for c in calls)


def family_overrides():
    """{source_kind: switch or None} from the `overrides` dict literal inside feature_available."""
    tree = _tree(BACKEND / 'apps/integrations/recipients_selection.py')
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'feature_available')
    dictionary = next((n.value for n in ast.walk(function) if isinstance(n, ast.Assign)
                       and any(getattr(t, 'id', None) == 'overrides' for t in n.targets)), None)
    if not isinstance(dictionary, ast.Dict) or not all(isinstance(v, ast.Constant) for v in dictionary.values):
        return None
    return {k.value: v.value for k, v in zip(dictionary.keys, dictionary.values)}


def family_gate_parts():
    """Every module/capability key a notification family can map to: FEATURE_MODULES values and the
    non-None source-kind overrides inside feature_available, split on the any-of `|`."""
    from tests.census.registry_readers_census_D13 import dictionary_values
    values = dictionary_values('apps/integrations/recipients_selection.py', 'FEATURE_MODULES')
    overrides = family_overrides()
    if overrides is None:
        return None
    values |= {value for value in overrides.values() if isinstance(value, str)}
    return {part for value in values for part in value.split('|')}


def warranty_modules():
    tree = _tree(BACKEND / 'apps/warranty/access.py')
    helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'action_and_module_for_warranty')
    values = {ret.value.elts[1].value for ret in ast.walk(helper) if isinstance(ret, ast.Return)
              and isinstance(ret.value, ast.Tuple) and isinstance(ret.value.elts[1], ast.Constant)}
    returns = [ret for ret in ast.walk(helper) if isinstance(ret, ast.Return)]
    return values if values and len(values) == len(returns) else None


def donation_features():
    """`features=` values passed to the fundraising guard, directly or through donation_write(**requirements)."""
    keys = set()
    skip = ('require_fundraising_locked(makerspace_id, key, **requirements)',)
    for target in (('apps.payments.donations.gates', 'require_fundraising_locked'),
                   ('apps.payments.donations.gates', 'donation_write')):
        for path, source in _sources():
            if target[1] not in source:
                continue
            owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
            found, forwards, unknown = _scan(source, owner, target, None, 'features', (), False,
                                             imported_constants(path), skip)
            if unknown or forwards:
                return None
            keys |= found
    return keys


def _vararg_forward(module, function, start, seen=()):
    """Literal modules passed to `function(..., *modules)` from `start`, following `*param` forwards."""
    keys = set()
    for path, source in _sources():
        if not re.search(call_pattern(function), source):
            continue
        owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        tree = ast.parse(source)
        names = _imports(tree, owner, False)
        parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or _target(call.func, names, owner, ()) != (module, function):
                continue
            for index, argument in enumerate(call.args[start:], start):
                if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    keys.add(argument.value)
                elif isinstance(argument, ast.Starred) and isinstance(argument.value, ast.Name):
                    top = call
                    while top in parents and not (isinstance(top, ast.FunctionDef) and isinstance(parents.get(top), ast.Module)):
                        top = parents[top]
                    params = [a.arg for a in top.args.args] if isinstance(top, ast.FunctionDef) else []
                    name = argument.value.id
                    if name in params and (owner, top.name, name) not in seen:
                        inner = _positional_forward(owner, top.name, params.index(name), seen + ((owner, top.name, name),))
                        if inner is None:
                            return None
                        keys |= inner
                    elif name not in params:
                        return None
                else:
                    return None
            if call.keywords:
                return None
    return keys


def _positional_forward(module, function, position, seen):
    """Literal tuples/lists passed at `position` of `function`."""
    keys = set()
    for path, source in _sources():
        if not re.search(call_pattern(function), source):
            continue
        owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        tree = ast.parse(source)
        names = _imports(tree, owner, False)
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or _target(call.func, names, owner, ()) != (module, function):
                continue
            if len(call.args) <= position or not isinstance(call.args[position], (ast.Tuple, ast.List)):
                return None
            for item in call.args[position].elts:
                if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
                    return None
                keys.add(item.value)
    return keys


ITEM_ROOM_TEXT = 'ITEM_ROOM = {areas.INVENTORY: areas.MAINTENANCE[areas.INVENTORY], areas.ROOMS: areas.MAINTENANCE[areas.ROOMS]}'


def area_map(name):
    from tests.census.discovery_census_D13 import literal_constant
    value = literal_constant(BACKEND / AREAS_FILE, name)
    return value.values() if isinstance(value, dict) else ()


def contribution_features():
    """Every capability the contributions package can pass as `feature`: keyword values, assignments and
    the `_feature` helper's returns. Any value built from anything but literals, names and ternaries refuses."""
    allowed = (ast.Constant, ast.Name, ast.Attribute, ast.IfExp, ast.Compare, ast.Dict, ast.Load, ast.Eq, ast.Call,
               ast.Subscript, ast.BoolOp, ast.And, ast.Or, ast.keyword)
    keys = set()
    for path, source in _sources():
        if 'apps/events/contributions/' not in path.relative_to(BACKEND).as_posix():
            continue
        tree = ast.parse(source)
        values = []
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == 'feature':
                values.append(node.value)
            elif isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'feature' for t in node.targets):
                values.append(node.value)
            elif isinstance(node, ast.FunctionDef) and node.name == '_feature':
                values.extend(r.value for r in ast.walk(node) if isinstance(r, ast.Return) and r.value)
        for value in values:
            for item in ast.walk(value):
                if not isinstance(item, allowed):
                    return None
                if isinstance(item, ast.Call) and ((getattr(item.func, 'id', None) or getattr(item.func, 'attr', None)) not in {'_feature', 'get'}):
                    return None
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    keys.add(item.value)
    from apps.makerspaces.capability_definitions import FEATURES
    return {key for key in keys if key in FEATURES} if keys else None


def area_switches():
    """The four per-area switch maps `areas_on` is called with, plus every literal/forwarded `on` caller."""
    from tests.census.discovery_census_D13 import literal_constant
    tree = _tree(BACKEND / AREAS_FILE)
    maps = set()
    for path, source in _sources():
        if 'areas_on' not in source and 'require_any' not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            name = getattr(node.func, 'attr', None) or getattr(node.func, 'id', None) if isinstance(node, ast.Call) else None
            if name in {'areas_on', 'require_any'}:
                argument = node.args[1] if len(node.args) > 1 else None
                if isinstance(argument, ast.Name) and argument.id == 'keys_by_area':
                    continue
                if isinstance(argument, ast.Name) and argument.id == 'ITEM_ROOM' and ITEM_ROOM_TEXT in source:
                    maps.add('MAINTENANCE')  # a two-entry subset of MAINTENANCE, pinned by its exact text
                    continue  # require_any forwarding to areas_on; its own callers are checked in this loop
                if not (isinstance(argument, ast.Name) and argument.id in {'REPAIRS', 'REPORTING', 'MAINTENANCE', 'TOBUY'}
                        or isinstance(argument, ast.Attribute) and argument.attr in {'REPAIRS', 'REPORTING', 'MAINTENANCE', 'TOBUY'}):
                    return None
                maps.add(argument.id if isinstance(argument, ast.Name) else argument.attr)
    keys = set()
    for name in maps:
        value = literal_constant(BACKEND / AREAS_FILE, name)
        keys |= set(value.values()) if isinstance(value, dict) else set()
    del tree
    return keys or None


def procurement_sweep_keys(path, line):
    """Resolve the capability column of the sweep's local variants tuple."""
    from tests.census.discovery_census_D13 import _assignments
    from tests.census.finite_keys_census_D13 import iteration_bindings, strings

    source = BACKEND / path
    function = next(node for node in _tree(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "sweep_auto_drafts")
    loops = [node for node in function.body if isinstance(node, ast.For)
             and isinstance(node.iter, ast.Name) and node.lineno < line <= node.end_lineno]
    if len(loops) != 1:
        return None
    loop = loops[0]
    assignments = [(statement, value) for statement in function.body
                   for name, value in _assignments(statement) if name == loop.iter.id]
    if len(assignments) != 1:
        return None
    statement, variants = assignments[0]
    if not statement.lineno < loop.lineno or not isinstance(variants, ast.Tuple):
        return None
    writes = {loop.iter.id, "key"}
    target_nodes = set(ast.walk(loop.target))
    if any(isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del))
           and node.id in writes and statement.end_lineno < node.lineno < line
           and node not in target_nodes for node in ast.walk(function)):
        return None
    values = strings(iteration_bindings(loop.target, variants, imported_constants(source)).get("key"))
    return set(values) if values else None


def dynamic_keys(path, function, kind, expression, line=None):
    if _forwards_family(path, line):
        return set()
    if path in {'apps/events/feature_gates.py', 'apps/events/judging/feature.py', 'apps/events/services_capability_rules.py',
                'apps/integrations/notification_catalog_money.py'}:
        from tests.census.dynamic_events_census_D13 import event_gate_keys
        return event_gate_keys(path, function, expression)
    if (path, function) == ('apps/integrations/recipients_selection.py', 'feature_available') and expression == 'part':
        parts = family_gate_parts()
        return None if parts is None else {p for p in parts if ('.' in p) == (kind == 'feature')}
    if path.startswith('apps/events/contributions/') and expression in {'self.feature', 'feature'}:
        return contribution_features()
    family = channel_family(path, function, kind, expression)
    if family is not NO_MATCH:
        return family
    if (path, function, expression) == ('apps/operations/reports_j_common.py', 'area_spaces', 'module'):
        return _vararg_forward('apps.operations.reports_j_common', 'area_spaces', 1)
    if (path, function, expression) == ('apps/operations/reminder_sweeper.py', '_source_enabled', f'source.{kind}'):
        from tests.census.reminder_keys_census_D13 import reminder_source_keys
        return reminder_source_keys(kind)
    if line is not None and (path, function, kind, expression) == (
            'apps/procurement/auto_drafts.py', 'sweep_auto_drafts', 'feature', 'key'):
        return procurement_sweep_keys(path, line)
    if (path, function, expression) == ('apps/events/website_section_registry.py', 'project_provider', 'provider.feature'):
        from tests.census.dynamic_providers_census_D13 import provider_registry_is_empty
        return set() if provider_registry_is_empty() else None
    if (path, function, kind, expression) == ('apps/hardware_requests/queue_views.py', '_require_action', 'module', 'module'):
        from tests.census.r_final_dynamic_census_D13 import require_action_modules
        return require_action_modules()
    if (path, function, kind, expression) == ('apps/hardware_requests/queue_views.py', 'ActiveLoansView.get_queryset', 'module', 'module'):
        from tests.census.r_final_dynamic_census_D13 import active_loan_modules
        return active_loan_modules()
    from tests.census.gate_forwards_census_D13 import gate_forward_keys  # CLOSURES, then the forwarded shared gates
    if (keys := gate_forward_keys(path, function, kind, expression, CLOSURES)) is not NO_MATCH:
        return keys
    if (path, function) == ('apps/hardware_requests/self_checkout_views.py', '_require_module'):
        return set() if unreachable_helper(path, function) else None
    if (path, function, kind) == ('apps/warranty/access.py', 'enforce', 'module'):
        return warranty_modules()
    if (path, function, kind, expression) == ('apps/payments/donations/gates.py', 'require_fundraising_locked',
                                              'feature', 'feature'):
        return donation_features()
    if (path, function, expression) == ('apps/maintenance/repairs/channels.py', '_messaging', 'channel'):
        from tests.census.technician_keys_census_D13 import technician_channels
        return technician_channels()
    if (path, function, kind, expression) == ('apps/maintenance/repairs/areas.py', 'on', 'feature', 'key'):
        work = (BACKEND / 'apps/maintenance/repairs/services_work.py').read_text(encoding='utf-8')
        if 'key = areas.TOBUY.get(issue.area)' not in work:  # the one local-variable caller, pinned by text
            return None
        closed = forwarded_callers('apps.maintenance.repairs.areas', 'on', 'key',
                                   skip=('on(space, keys[area])', 'areas.on(issue.makerspace, key)'))
        maps = area_switches()
        return None if closed is None or maps is None else closed | maps | set(area_map('TOBUY'))
    return None
