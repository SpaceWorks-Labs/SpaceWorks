"""Round 17: the two event command-capability readers resolved from product source (split out of dynamic_keys_census_D13).

`events/feature_gates.require_feature(event, key)` and `events/judging/feature.require_capability(event, key)` read their
`key` operand. Their callers are literal constants (followed by `forwarded_callers`) plus ONE forwarding call each inside
`events/services_capability_rules.admit_declared`, which walks the dependency tuple of a command taken from
`COMMAND_CAPABILITIES` (the table in `services_capabilities`). The key set is therefore:
    literal callers  UNION  the dependency strings of that table that the evaluator hands to the guard.
The evaluator is pinned structurally (its if/elif chain, the two branches and their exact calls) and so is its only
caller, so a new dispatch branch, a second caller or a non-literal dependency makes the resolver answer None again.
"""
import ast

from tests.census.caller_keys_census_D13 import _sources
from tests.census.discovery_census_D13 import _tree
from tests.census.forward_keys_census_D13 import forwarded_callers
from tests.census.reader_keys_census_D13 import BACKEND

RULES = 'apps/events/services_capability_rules.py'
TABLE = 'apps/events/services_capabilities.py'
GATES = {'apps/events/feature_gates.py': 'require_feature', 'apps/events/judging/feature.py': 'require_capability'}
FEATURE_CALLS = ('require_feature(event.makerspace, feature)', 'require_feature(target.makerspace, feature)',
                 'require_feature(target, key)')
JUDGE_CALLS = ("require_capability(target, key.removeprefix('judge:'))",)
# The last branches of the evaluator's if/elif chain, innermost last: (test, statements of the branch body).
TAIL = (("key.startswith('judge:')", ('from .judging.feature import require_capability',
                                      "require_capability(target, key.removeprefix('judge:'))")),
        ("'.' not in key", ('require_module(target.makerspace, key)',)))
ELSE = ('from .feature_gates import require_feature', 'require_feature(target, key)')


def _chain(node):
    """[(test, body, orelse-or-final-else)] of an if/elif chain starting at `node`."""
    rows = []
    while isinstance(node, ast.If):
        rows.append((ast.unparse(node.test), tuple(ast.unparse(s) for s in node.body)))
        last = node.orelse
        node = last[0] if len(last) == 1 and isinstance(last[0], ast.If) else None
        if node is None:
            return rows, tuple(ast.unparse(s) for s in last)
    return rows, ()


def evaluator_is_pinned():
    function = next((n for n in _tree(BACKEND / RULES).body if isinstance(n, ast.FunctionDef) and n.name == 'admit_declared'), None)
    loop = next((n for n in function.body if isinstance(n, ast.For) and ast.unparse(n.iter) == 'dependencies'), None) if function else None
    if loop is None:
        return False
    branch = next((s for s in loop.body if isinstance(s, ast.If) and ast.unparse(s.test) == "key.startswith(('@application_subject:', '@application_form:'))"), None)
    if branch is None:
        return False
    rows, final = _chain(branch)
    tail = tuple(rows[-2:])
    return (tuple((test, body) for test, body in tail) == TAIL and final == ELSE
            and not any(test == "key.startswith('judge:')" for test, _ in rows[:-2]))


def only_caller_is_the_table():
    """`admit_declared` is called exactly once, with `COMMAND_CAPABILITIES[command]` as its dependency tuple."""
    calls = []
    for path, source in _sources():
        if 'admit_declared' not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and (getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)) == 'admit_declared':
                calls.append((path.relative_to(BACKEND).as_posix(), ast.unparse(node.args[1]) if len(node.args) > 1 else None))
    return calls == [(TABLE, 'COMMAND_CAPABILITIES[command]')]


def table_dependencies():
    """Every dependency string of COMMAND_CAPABILITIES, or None when an entry is not a tuple of string constants."""
    node = next((n for n in _tree(BACKEND / TABLE).body if isinstance(n, ast.Assign)
                 and any(getattr(t, 'id', None) == 'COMMAND_CAPABILITIES' for t in n.targets)), None)
    if node is None or not isinstance(node.value, ast.Dict):
        return None
    found = []
    for value in node.value.values:
        if not isinstance(value, ast.Tuple) or not all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts):
            return None
        found.extend(e.value for e in value.elts)
    return found


def table_keys(prefix):
    """The strings the evaluator hands to the guard: `judge:` ones to the capability guard, dotted ones to the feature guard."""
    if not (evaluator_is_pinned() and only_caller_is_the_table()):
        return None
    dependencies = table_dependencies()
    if dependencies is None:
        return None
    names = {d.split('?', 1)[0] for d in dependencies if not d.startswith('@')}
    if prefix:
        return {n[len('judge:'):] for n in names if n.startswith('judge:')}
    return {n for n in names if '.' in n and not n.startswith('judge:')}


def event_gate_keys(path, function, expression=None):
    if path in {RULES, 'apps/integrations/notification_catalog_money.py'}:
        from tests.census.dynamic_templates_census_D13 import template_gate_keys
        return template_gate_keys(path, function, expression)
    if GATES.get(path) != function:
        return None
    judging = path.endswith('judging/feature.py')
    forwarded = (forwarded_callers('apps.events.judging.feature', 'require_capability', 'key', skip=JUDGE_CALLS) if judging
                 else forwarded_callers('apps.events.feature_gates', 'require_feature', 'key', skip=FEATURE_CALLS))
    declared = table_keys(judging)
    return None if forwarded is None or declared is None else set(forwarded) | declared
