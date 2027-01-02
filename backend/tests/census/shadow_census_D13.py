"""Round 16 (decision 670): a switch line that the reader's OWN earlier guard shadows.

Some readers read a switch twice on one path: an earlier unconditional guard (`require_module(space, 'request_workflow')`)
and a later line for the key under test (`require_feature(space, 'loans.enabled')`). When the key is off, the earlier guard
is off too (an inventory-only module follows the master switch; a feature follows the modules it requires), so the later
line cannot execute in the off phase and `reader_cycle` cannot require it there.

`shadow_cycle` keeps the contract strict instead of relaxing it:
* ON / RESTORED: every discovered line of the key runs AND its switch operand is read (the same assertion as `reader_cycle`);
* OFF: a discovered line with an earlier unconditional guard (found by AST, a direct sibling statement on the line's own
  path, literal key) that the real platform reads as off right now is shadowed: the reader is called asking for THAT
  guard's refusal, must give the documented refusal, and the shadowed line must not have executed.
A line with no off earlier guard is not shadowed: it must run and read its operand in the off phase (a case where no line is
shadowed belongs to `reader_cycle`). A shadowed line that does run turns the case red.
"""
import ast

from tests.census.links_census_D13 import BACKEND, gate_sites

MODULE_GUARDS = frozenset({'require_module', 'require_module_locked', 'require_module_for_servable'})
FEATURE_GUARDS = frozenset({'require_feature', 'require_feature_locked'})
TESTS = frozenset({'module_enabled', 'feature_enabled'})
MEMBERSHIP_GUARDS = frozenset({'require_membership_feature', 'require_membership_feature_locked'})  # raise module_off('membership') first


def _name(call):
    return call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, 'attr', '')


def _literal(call):
    return next((arg.value for arg in call.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)), None)


def _resolved(call, tree):
    """The string a switch call names: a literal argument, else a module constant (own or imported) passed by name.

    An own constant may be a plain assignment or a tuple unpack of literals (`A, B = ("a", "b")`); anything else, or an import
    that cannot be resolved to a string, gives None (no guard is claimed)."""
    literal = _literal(call)
    if literal is not None or tree is None:
        return literal
    for arg in call.args[1:]:
        wanted = getattr(arg, 'id', None)
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and any((a.asname or a.name) == wanted for a in node.names):
                if node.level or not node.module:
                    return None
                from importlib import import_module
                try:
                    value = getattr(import_module(node.module), wanted, None)
                except ImportError:
                    return None
                return value if isinstance(value, str) else None
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == wanted and isinstance(node.value, ast.Constant)                         and isinstance(node.value.value, str):
                    return node.value.value
                if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple)                         and len(target.elts) == len(node.value.elts):
                    for name, value in zip(target.elts, node.value.elts):
                        if getattr(name, 'id', None) == wanted and isinstance(value, ast.Constant) and isinstance(value.value, str):
                            return value.value
    return None


def _test(call, tree=None):
    """(kind, key) for a boolean switch read whose False answer proves that switch off, else None."""
    name = _name(call)
    if name in TESTS and _literal(call) is not None:
        return ('module' if name == 'module_enabled' else 'feature'), _literal(call)
    if name == 'membership_feature_on':  # `module_enabled(membership) and feature_enabled(...)`: False whenever the module is off
        return 'module', 'membership'
    if name == 'capability_on' and _resolved(call, tree) is not None:
        return 'feature', _resolved(call, tree)
    return None


def _guard(statement, tree=None):
    """(kind, key) when `statement` is itself an unconditional literal switch guard, else None."""
    if isinstance(statement, (ast.Expr, ast.Assign, ast.Return)) and isinstance(statement.value, ast.Call):
        call = statement.value
        if _name(call) in MEMBERSHIP_GUARDS:
            return 'module', 'membership'
        key = _resolved(call, tree)  # a literal, or a module constant (own or imported) passed by name
        if key is not None and _name(call) in MODULE_GUARDS:
            return 'module', key
        if key is not None and _name(call) in FEATURE_GUARDS:
            return 'feature', key
    if (isinstance(statement, ast.If) and isinstance(statement.test, ast.UnaryOp) and isinstance(statement.test.op, ast.Not)
            and isinstance(statement.test.operand, ast.Call) and _test(statement.test.operand, tree) is not None
            and statement.body and isinstance(statement.body[-1], (ast.Return, ast.Raise)) and not statement.orelse):
        return _test(statement.test.operand, tree)
    return None


def _definition(path, function):
    tree = ast.parse((BACKEND / path).read_text(encoding='utf-8'))
    node = tree
    for part in function.split('.'):
        node = next((child for child in ast.walk(node) if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and child.name == part and child is not node), None)
        assert node is not None, (path, function, 'definition not found')
    return tree, node


def _helper_guards(tree, statement):
    """Guards that a same-module helper called by `statement` runs unconditionally first (one level: `_gated_space(...)`)."""
    if not isinstance(statement, (ast.Expr, ast.Assign, ast.Return)) or not isinstance(statement.value, ast.Call):
        return []
    call = statement.value
    helper, scope = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and isinstance(call.func, ast.Name)
                          and n.name == call.func.id), None), tree
    if helper is None and isinstance(call.func, ast.Name):  # a helper imported from another module of the backend
        source = next((n.module for n in tree.body if isinstance(n, ast.ImportFrom) and n.module and n.level == 0
                       and any((a.asname or a.name) == call.func.id for a in n.names)), None)
        path = BACKEND / (source.replace('.', '/') + '.py') if source else None
        if path is not None and path.is_file():
            scope = ast.parse(path.read_text(encoding='utf-8'))
            helper = next((n for n in scope.body if isinstance(n, ast.FunctionDef) and n.name == call.func.id), None)
    return [guard for inner in (helper.body if helper else ()) for guard in [_guard(inner, scope)] if guard]


def _dynamic_guards(definition, sibling, line):
    """`if name: require_module(x, name)` ahead of a later `require_module(y, name)` on `line`: the SAME key, held in a variable.

    The key is None here and means "the key under test" (the case's upstream); shadow_cycle fills it in."""
    if not (isinstance(sibling, ast.If) and isinstance(sibling.test, ast.Name) and len(sibling.body) == 1 and not sibling.orelse):
        return []
    inner, name = sibling.body[0], sibling.test.id

    def same(call):
        return isinstance(call, ast.Call) and _name(call) in MODULE_GUARDS and len(call.args) >= 2             and isinstance(call.args[1], ast.Name) and call.args[1].id == name
    later = [c for c in ast.walk(definition) if same(c) and c.lineno == line]
    return [('module', None)] if isinstance(inner, ast.Expr) and same(inner.value) and later else []


def _operand_guards(statement, line, tree=None):
    """Literal switch reads that an `and` chain evaluates BEFORE the operand on `line`, on a different line.

    `a and b`: `b` only runs when `a` was true, so an off `a` shadows `b`. Only expressions evaluated unconditionally
    from the statement are followed (not lambdas, comprehensions, the arms of a ternary or the tail of an `or`)."""
    root = statement.test if isinstance(statement, ast.If) else getattr(statement, 'value', None)
    found = []

    def holds(node):
        return getattr(node, 'lineno', 0) <= line <= (getattr(node, 'end_lineno', None) or getattr(node, 'lineno', 0))

    def visit(node):
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) or not holds(node):
            return
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                inside = next((i for i, value in enumerate(node.values) if holds(value)), None)
                for value in node.values[:inside]:
                    if isinstance(value, ast.Call) and value.lineno != line and _test(value, tree) is not None:
                        found.append((value.lineno, *_test(value, tree)))
                if inside is not None:
                    visit(node.values[inside])
            else:
                # An `or` operand runs only after the earlier ones, but any `and` chain INSIDE the operand holding `line`
                # still reads its own earlier operands first, so descend into that operand rather than only the first.
                inside = next((i for i, value in enumerate(node.values) if holds(value)), None)
                if inside is not None:
                    visit(node.values[inside])
            return
        if isinstance(node, ast.IfExp):
            visit(node.test)
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    if root is not None:
        visit(root)
    return found


def earlier_guards(path, function, line):
    """[(guard line, kind, key)]: guards that must have run before `line` on every path that reaches it."""
    from tests.census.shadow_flags_census_D13 import flag_guards  # round 26: guards under a flag parameter
    tree, definition = _definition(path, function)
    return _own_guards(tree, definition, line) + flag_guards(tree, definition, line)


def flag_guard_lines(path, function, line):
    """The lines of the flag-parameter guards among `earlier_guards` (shadow_cycle requires them to have run)."""
    from tests.census.shadow_flags_census_D13 import flag_guards
    tree, definition = _definition(path, function)
    return {row[0] for row in flag_guards(tree, definition, line)}


def _own_guards(tree, definition, line):
    found, block = [], definition.body
    while True:
        statement = next((s for s in block if s.lineno <= line <= (s.end_lineno or s.lineno)), None)
        if statement is None:
            return found
        for sibling in block:
            if sibling is statement:
                break
            for guard in [g for g in [_guard(sibling, tree)] if g] + _helper_guards(tree, sibling) + _dynamic_guards(definition, sibling, line):
                found.append((sibling.lineno, *guard))
        found += _operand_guards(statement, line, tree)
        inner = [candidate for field in ('body', 'orelse', 'finalbody') for candidate in [getattr(statement, field, None)]
                 if isinstance(candidate, list) and any(s.lineno <= line <= (s.end_lineno or s.lineno) for s in candidate)]
        if not inner:
            return found
        block = inner[0]


def guard_off(space, kind, key):
    from apps.makerspaces.platform import feature_enabled, module_enabled
    space.refresh_from_db()
    return not (module_enabled(space, key) if kind == 'module' else feature_enabled(space, key))


def asked_key(kind, key):
    return key if kind == 'module' else 'feature:' + key


def required_lines(upstream, readers):
    return {(path, line) for (_, key), sites in gate_sites().items() if key == upstream
            for path, function, line in sites if (path, function) in readers}


def shadow_cycle(space, upstream, call, *, expected_on, expected_off, readers):
    """`call(space, key)` is the case's reader call; the off phase asks for the shadowing guard's key."""
    from apps.makerspaces.staff_limit_release import staff_limits_confirmed
    from tests.census.read_sites_census_D13 import _reinstall_modules, _uninstall_dependents, observed
    from tests.census.switches_census_D13 import flip_module, set_feature, upstream_switch
    required = required_lines(upstream, readers)
    assert required, (upstream, readers, 'reader has no discovered read site')
    guards = {(path, line): earlier_guards(path, function, line)
              for (_, name), sites in gate_sites().items() if name == upstream
              for path, function, line in sites if (path, function) in readers}
    original_features, original_modules = set(space.enabled_features), set(space.enabled_modules)
    kind, key = upstream_switch(upstream)
    assert kind != 'none', (upstream, 'a core module has no off phase')
    flagged = {(path, line): flag_guard_lines(path, function, line)
               for (_, name), sites in gate_sites().items() if name == upstream
               for path, function, line in sites if (path, function) in readers}
    guards = {site: [(row[0], row[1], row[2] or key) for row in rows] for site, rows in guards.items()}
    for phase, expected in (('on', expected_on), ('off', expected_off), ('restored', expected_on)):
        if phase != 'on':
            with staff_limits_confirmed():  # a switch that widens staff reach asks a person first
                if kind in {'feature', 'master'}:
                    set_feature(space, key, on=phase == 'restored')
                else:
                    if phase == 'off':
                        _uninstall_dependents(space, upstream)
                    flip_module(space, upstream, on=phase == 'restored')
                    if phase == 'restored':
                        _reinstall_modules(space, original_modules)
                        for feature in sorted(original_features - set(space.enabled_features)):
                            set_feature(space, feature, on=True)
        if phase != 'off':
            result, executed = observed(lambda: call(space, upstream))
            assert result == expected, (upstream, phase, result, expected)
            assert required <= executed, (upstream, phase, 'unexecuted reads', sorted(required - executed))
            assert {(path, line, upstream) for path, line in required} <= executed.switches, (upstream, phase, 'operand unread')
            continue
        chosen, direct = {}, set()
        for site, rows in guards.items():
            live = [row for row in rows if guard_off(space, row[1], row[2])]
            if live:
                chosen[site] = live[0]
            else:
                direct.add(site)  # no earlier guard is off: this line must run and read its operand in the off phase too
        names = {asked_key(guard[1], guard[2]) for guard in chosen.values()}
        assert chosen, (upstream, 'no line of this reader is shadowed; use reader_cycle')
        assert names <= {upstream} if direct else len(names) == 1, (upstream, 'one guard key per case; split it', sorted(names))
        asked = upstream if direct else next(iter(names))
        result, executed = observed(lambda: call(space, asked))
        assert result == expected, (upstream, phase, asked, result, expected)
        assert not set(chosen) & executed, (upstream, phase, 'a shadowed line ran', sorted(set(chosen) & executed))
        for site, row in chosen.items():  # round 26: a flag-parameter guard must itself have run, not merely been found
            if row[0] in flagged[site]:
                assert (site[0], row[0]) in executed, (upstream, phase, 'the flag guard did not run', site, row)
        assert direct <= executed, (upstream, phase, 'unexecuted direct reads', sorted(direct - executed))
        assert {(path, line, upstream) for path, line in direct} <= executed.switches, (upstream, phase, 'operand unread')
