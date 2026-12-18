"""Round-3 lock-switch helpers for D03 (CENSUS-D03-CLOSE round 3). Source-derived on every run.

The repo's row accessors take a boolean switch so one function serves readers and writers:

    def current(obligation, *, lock=False):
        rows = Revision.objects
        if lock:
            rows = rows.select_for_update()
        return rows.filter(obligation=obligation).first()

and writers call `current(obligation, lock=True)`. The generic helper resolver refuses these (two bindings of
`rows`). `flag_value` folds the switch ONLY for a call that passes the literal `True`, then interprets the
helper's straight-line body: single-Name assignments, `if <switch>:` blocks of single-Name assignments, a final
`return`. Any other statement shape, an early return, a call that passes anything but a literal `True`, or a
switch that is rebound makes it fail closed (None).
They never certify admission/aggregate logic or the loser's error mapping.
"""
import ast
import copy


class Fold(ast.NodeTransformer):
    """Replace `<a> if <switch> else <b>` by `<a>` (or `<b>` for `not <switch>`) for the switches being True."""

    def __init__(self, switches):
        self.switches = switches

    def visit_IfExp(self, node):
        self.generic_visit(node)
        test = node.test
        if isinstance(test, ast.Name) and test.id in self.switches:
            return node.body
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) \
                and isinstance(test.operand, ast.Name) and test.operand.id in self.switches:
            return node.orelse
        return node


def switch_state(test, switches):
    """True: the block runs; False: it is skipped; None: not a switch test."""
    if isinstance(test, ast.Name) and test.id in switches:
        return True
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) \
            and isinstance(test.operand, ast.Name) and test.operand.id in switches:
        return False
    return None


def single_assign(stmt):
    return isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)


def guard_only(stmt):
    """`if <anything>: raise ...` reads state but binds nothing."""
    return isinstance(stmt, ast.If) and not stmt.orelse and all(isinstance(s, ast.Raise) for s in stmt.body)


def rebinds(helper, names):
    return any(isinstance(n, ast.Name) and n.id in names and isinstance(n.ctx, (ast.Store, ast.Del))
               for n in ast.walk(helper))


def flag_value(resolver, helper, switches, forwarded, path, tree, seen):
    """Abstract value (locked_row / locked_query / ...) the helper returns when `switches` are True, else None."""
    if not switches or rebinds(helper, switches):
        return None
    fold = Fold(switches)
    shell = ast.FunctionDef(name=helper.name, args=helper.args, body=[ast.Pass()], decorator_list=[],
                            returns=None, type_comment=None, lineno=helper.lineno, col_offset=0)
    env = dict(forwarded)

    def evaluate(expr):
        return resolver.expression(fold.visit(copy.deepcopy(expr)), path, tree, shell, env, seen)

    body = [s for s in helper.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    for index, stmt in enumerate(body):
        if single_assign(stmt):
            env[stmt.targets[0].id] = evaluate(stmt.value)
        elif isinstance(stmt, ast.If) and switch_state(stmt.test, switches) is not None and not stmt.orelse:
            if not all(single_assign(s) for s in stmt.body):
                return None
            if switch_state(stmt.test, switches):
                for inner in stmt.body:
                    env[inner.targets[0].id] = evaluate(inner.value)
        elif guard_only(stmt) or isinstance(stmt, ast.Assert) or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
            continue
        elif isinstance(stmt, ast.Return) and index == len(body) - 1 and stmt.value is not None:
            return evaluate(stmt.value)
        else:
            return None
    return None
