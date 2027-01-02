"""Round 23 (lane C): the `admit_declared` line 96 dynamic read, resolved from product source.

The read is `require_feature(target.makerspace, context.get('feature'))` in the `@feature` branch of the command evaluator.
It can only run for a command whose dependency tuple holds `@feature` (`CMDS`, 33 entries of `COMMAND_CAPABILITIES`), and
`context['feature']` can only come from one of the call sites below. The answer is derived in four pinned steps; any step
that no longer matches the source returns None (the read is unresolved again):

1. the branch, the sole caller of `admit_declared` and the table shape are pinned (`dynamic_events_census_D13`);
2. every call in `apps/` that names one of the `CMDS` as a string constant is classified: `commands.run(feature=...)` (the
   `feature` expression), a `write_boundary` / `read_boundary` / `admit_capabilities` call with a literal `context` dict (its
   `feature` entry, or no entry), nothing else is accepted;
3. the value expressions are evaluated by a closed evaluator (constant, conditional of constants, a local name assigned only
   such values in the same function, `role_workflow._feature(...)`, whose body is pinned);
4. no other route can carry such a command or a `feature` entry: every non-constant `command` / `capability_command`
   argument in `apps/` is one of the pinned pass-through forms (`{actor: ...}` contexts only ever gain an `actor` key;
   `values` contexts are the bound parameters of the decorated functions, which must not have a `feature` parameter
   (a `**kwargs` binds as one entry, not as top-level keys), and whose derived command names are not in `CMDS`), and no code writes a `'feature'` key into a mapping outside
   the enumerated sites.
"""
import ast

from tests.census.caller_keys_census_D13 import _sources
from tests.census.discovery_census_D13 import _tree
from tests.census.reader_keys_census_D13 import BACKEND

RULES = 'apps/events/services_capability_rules.py'
TABLE = 'apps/events/services_capabilities.py'
ROLE = 'apps/events/contributions/role_workflow.py'
CHECKIN_SYNC = 'apps/events/services_checkin_sync.py'
BRANCH = ("feature = context.get('feature')", 'if feature:', 'from apps.makerspaces.guards import require_feature',
          'require_feature(target.makerspace, feature)')
FEATURE_FN = "def _feature(role):\n    return {'mentor': 'events.mentoring', 'volunteer': 'events.volunteering'}.get(role)"
OWNERS = ('apps/events/', 'apps/event_reimbursements/')
WRAPPERS = {'write_boundary': 'capability_context', 'read_boundary': 'context', 'admit_capabilities': 'context'}
# Non-constant command arguments the survey accepts: (path, callee, keyword) -> why no `CMDS` name can arrive there.
PASS_THROUGH = {
    ('apps/events/contributions/commands.py', 'write_boundary', 'command'): 'run default and callers (classified in step 2)',
    ('apps/events/contributions/sponsor_workflow.py', 'execute_command', 'command'): 'closed event.programme sponsor actions',
    ('apps/events/credentials/boundary.py', 'write_boundary', 'command'): 'credentials commands',
    ('apps/events/hackathons/admission_transactions.py', 'write_boundary', 'command'): 'hackathons commands',
    ('apps/events/judging/boundary.py', 'write_boundary', 'command'): 'judging commands',
    ('apps/events/orders_attendees.py', 'write_boundary', 'command'): 'order commands',
    ('apps/events/programme/commands.py', 'write_boundary', 'command'): 'programme commands',
    ('apps/events/programme/commands.py', '_execute_fenced', 'command'): 'programme commands',
    ('apps/events/programme/broadcast_preview.py', 'execute_command', 'command'): 'programme commands',
    ('apps/events/programme/forms.py', 'execute_command', 'command'): 'programme commands',
    ('apps/events/services_write_boundary.py', 'write_boundary', 'command'): 'event_write derived names (checked)',
}


def _rel(path):
    return path.relative_to(BACKEND).as_posix()


def _function(tree, name):
    return next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name), None)


def _step1():
    from tests.census.dynamic_events_census_D13 import only_caller_is_the_table
    function = _function(_tree(BACKEND / RULES), 'admit_declared')
    loop = next((n for n in function.body if isinstance(n, ast.For) and ast.unparse(n.iter) == 'dependencies'), None) if function else None
    branches = [n for n in ast.walk(loop) if isinstance(n, ast.If) and ast.unparse(n.test) == "key == '@feature'"] if loop else []
    if len(branches) != 1 or tuple(ast.unparse(s) for s in branches[0].body[:1]) != (BRANCH[0],):
        return False
    text = ast.unparse(ast.Module(body=branches[0].body, type_ignores=[])).splitlines()
    gets = [n for n in ast.walk(function) if isinstance(n, ast.Call) and ast.unparse(n) == "context.get('feature')"]
    return only_caller_is_the_table() and len(gets) == 1 and tuple(line.strip() for line in text) == BRANCH


def feature_commands():
    node = next((n for n in _tree(BACKEND / TABLE).body if isinstance(n, ast.Assign)
                 and any(getattr(t, 'id', None) == 'COMMAND_CAPABILITIES' for t in n.targets)), None)
    if node is None or not isinstance(node.value, ast.Dict):
        return None
    found = set()
    for key, value in zip(node.value.keys, node.value.values):
        if not (isinstance(key, ast.Constant) and isinstance(value, ast.Tuple)
                and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts)):
            return None
        if any(e.value.split('?', 1)[0] == '@feature' for e in value.elts):
            found.add(key.value)
    return found


def _role_values():
    function = _function(_tree(BACKEND / ROLE), '_feature')
    if function is None or ast.unparse(function) != FEATURE_FN:
        return None
    return {'events.mentoring', 'events.volunteering', None}


def _assigned(function, name):
    values = [n.value for n in ast.walk(function) if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    others = [n for n in ast.walk(function) if isinstance(n, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr))
              and getattr(getattr(n, 'target', None), 'id', None) == name]
    return None if others or not values else values


def _value(node, function, role):
    """The set of strings / None `node` can evaluate to, or the marker False when it is outside the closed evaluator."""
    if isinstance(node, ast.Constant) and (node.value is None or isinstance(node.value, str)):
        return {node.value}
    if isinstance(node, ast.IfExp):
        a, b = _value(node.body, function, role), _value(node.orelse, function, role)
        return False if a is False or b is False else a | b
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == '_feature':
        return role if role is not None else False
    if isinstance(node, ast.Name) and function is not None:
        rows = _assigned(function, node.id)
        parts = [_value(row, function, role) for row in rows] if rows else [False]
        return False if any(part is False for part in parts) else set().union(*parts)
    return False


def _enclosing(tree, call):
    best = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.lineno <= call.lineno <= (node.end_lineno or node.lineno):
            if best is None or node.lineno >= best.lineno:
                best = node
    return best


def _callee(call):
    return call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, 'attr', '')


def _context_value(call, role, tree):
    """The `feature` values of one wrapper call's literal context dict ({None} when it has no such entry)."""
    keyword = WRAPPERS[_callee(call)]
    expr = next((k.value for k in call.keywords if k.arg == keyword), None)
    if expr is None:
        return {None}
    if not isinstance(expr, ast.Dict) or any(not (isinstance(k, ast.Constant) and isinstance(k.value, str)) for k in expr.keys):
        return False
    for key, value in zip(expr.keys, expr.values):
        if key.value == 'feature':
            return _value(value, _enclosing(tree, call), role)
    return {None}


def _site_values(commands, role):
    values, seen = set(), set()
    for path, source in _sources():
        if not any(command in source for command in commands):
            continue
        tree = ast.parse(source)
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            named = [a.value for a in [*call.args, *(k.value for k in call.keywords)]
                     if isinstance(a, ast.Constant) and a.value in commands]
            if not named:
                continue
            seen |= set(named)
            if _callee(call) == 'run' and ast.unparse(call.func) == 'commands.run':
                expr = next((k.value for k in call.keywords if k.arg == 'feature'), None)
                part = False if expr is None else _value(expr, _enclosing(tree, call), role)
            elif _callee(call) in WRAPPERS:
                part = _context_value(call, role, tree)
            else:
                part = False
            if part is False:
                return None
            values |= part
    return None if seen != commands - {'contributions.commands.run'} else values


def _default_command():
    function = _function(_tree(BACKEND / 'apps/events/services_write_boundary.py'), 'write_boundary')
    names = [a.arg for a in function.args.kwonlyargs]
    default = function.args.kw_defaults[names.index('command')]
    return default.value if isinstance(default, ast.Constant) else None


def _external_uses_closed_command(call, commands):
    if _callee(call) != 'write_boundary' or len(call.args) != 1:
        return False
    keywords = {k.arg: k.value for k in call.keywords}
    if None in keywords or {'capability_command', 'capability_context', 'context'} & keywords.keys():
        return False
    command = keywords.get('command')
    return command is None or (
        isinstance(command, ast.Constant) and isinstance(command.value, str) and command.value not in commands
    )


def _closed_checkin_command(path, tree, call, argument, commands):
    if path != CHECKIN_SYNC:
        return False
    function = _enclosing(tree, call)
    return (function is not None and function.name == 'synchronize'
            and _value(argument, function, None) == {'services_checkin_sync.synchronize'}
            and 'services_checkin_sync.synchronize' not in commands)


def _routes_closed(commands):
    """Every non-constant command argument is a pinned pass-through; decorated functions never reach `CMDS` or carry `feature`."""
    found, decorated = set(), []
    for path, source in _sources():
        if not any(token in source for token in ('admit_capabilities', 'capability_command', 'write_boundary', 'read_boundary', 'event_write', 'ordinary_form', "'feature'")):
            continue
        rel = _rel(path)
        if not rel.startswith(OWNERS):
            if any(token in source for token in ('admit_capabilities', 'write_boundary', 'read_boundary', 'services_capabilities')):
                for call in (n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)):
                    if _callee(call) in {*WRAPPERS, 'admit_capabilities'} and not _external_uses_closed_command(call, commands):
                        return False
            continue
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                callee = _callee(node)
                if callee == 'admit_capabilities' and rel != 'apps/events/services_write_boundary.py':
                    command = node.args[1] if len(node.args) > 1 else None
                    if not isinstance(command, ast.Constant) and not _closed_checkin_command(rel, tree, node, command, commands):
                        return False
                for keyword in node.keywords:
                    if keyword.arg in ('command', 'capability_command') and not isinstance(keyword.value, ast.Constant):
                        if callee != 'write_boundary' or not _closed_checkin_command(rel, tree, node, keyword.value, commands):
                            found.add((rel, callee, 'command'))
                    # A constant '' (a mail's unused `feature`) is never a key: the evaluator skips an empty one.
                    if keyword.arg == 'feature' and callee == 'dict' and not (
                            isinstance(keyword.value, ast.Constant) and keyword.value.value == ''):
                        return False
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store) and ast.unparse(node.slice) == "'feature'":
                return False
            if isinstance(node, ast.Call) and _callee(node) in ('setdefault', 'update') and node.args and ast.unparse(node.args[0]) == "'feature'" and rel.startswith('apps/events/'):
                return False
            if isinstance(node, ast.FunctionDef) and any(ast.unparse(d).split('(')[0] in ('event_write', 'ordinary_form') for d in node.decorator_list):
                decorated.append((rel, node))
    if not found <= set(PASS_THROUGH) or _default_command() in commands:
        return False
    for rel, node in decorated:
        derived = rel.removeprefix('apps/events/').removesuffix('.py').replace('/', '.') + '.' + node.name
        names = {a.arg for a in [*node.args.args, *node.args.kwonlyargs]}
        if derived in commands or 'feature' in names:  # `**kw` binds as ONE entry, never a top-level key
            return False
    return True


def admit_feature_keys():
    """The feature keys `admit_declared` line 96 can hand to `require_feature`, or None when a pinned step no longer holds."""
    commands = feature_commands()
    role = _role_values()
    if not commands or role is None or not _step1() or not _routes_closed(commands):
        return None
    values = _site_values(commands, role)
    return None if values is None else {value for value in values if value}
