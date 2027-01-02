"""Guard shapes the D07 deriver understands beyond a lone `if not can(A): 403` (round 2 of the close, stdlib AST only).

Clause kinds, besides the earlier ALL / FILTER:
* `any`     - the role must hold AT LEAST ONE listed action: `if not any(can(u, a, s) for a in CONST): 403`,
              `if not (can(u, A, s) or can(u, B, s)): 403`. Checked at runtime against the recorded `can()` calls.
* `grant`   - a RESOURCE gate (event / bookings space) whose base leg is a tenant action: `event_authority.get_event`,
              `.require`, `.can_manage_grants` admit the base action holder OR a per-resource staff grant. The catalogue
              roles hold no resource grants, so the matrix decides them by the base action alone; the recorded
              `rbac.can(base)` that the base leg makes is what verify_policy demands.
* `machine` - the per-machine tiers of `machines/access_core.py`; the Machine scoping rules in docs/INVARIANTS.md make
              MANAGE_MACHINES (in scope) the tier every catalogue role is decided by (the type-manager and per-machine
              operator tiers need direct managing_action / operator rows the matrix roles do not hold).
A guard is understood only when its body refuses with a 403 (404 guards stay named gaps) and every authority-bearing
operand is one of the shapes above; operands that carry no authority question are state terms that are false for the
control and for every fixture role alike. Wrong derivations still turn red: every catalogue role is run at runtime.
"""
import ast

from tests.census.adapters.d07_derive_source import _is_403, _name

MANAGE_EVENTS, MANAGE_BOOKINGS, MANAGE_MACHINES = "manage_events", "manage_bookings", "manage_machines"
# (module, function) -> (base action, index of the permission argument or None)
GRANT_GATES = {
    ("apps.events.event_authority", "get_event"): (MANAGE_EVENTS, 2),
    ("apps.events.event_authority", "require"): (MANAGE_EVENTS, 2),
    ("apps.events.event_authority", "can_manage_grants"): (MANAGE_EVENTS, None),
    ("apps.events.contributions.commands", "run"): (MANAGE_EVENTS, "permission"),  # the programme command runner
    ("apps.events.judging.boundary", "mutation"): (MANAGE_EVENTS, "unless:owner"),  # owner=True is the member path
    ("apps.bookings.booking_authority", "get_space"): (MANAGE_BOOKINGS, 2),
    ("apps.bookings.booking_authority", "require"): (MANAGE_BOOKINGS, 2),
    ("apps.bookings.booking_authority", "can_manage_grants"): (MANAGE_BOOKINGS, None),
}
GRANT_PREDICATES = {("apps.events.event_authority", "can"), ("apps.events.event_authority", "can_manage_grants"),
                    ("apps.bookings.booking_authority", "can"), ("apps.bookings.booking_authority", "can_manage_grants")}
MACHINE_PREDICATES = {"can_manage_machine", "can_operate_machine", "can_create_machine", "can_retire_machine",
                      "can_unretire_machine", "can_delegate_operators", "is_machine_admin"}
CONTAINERS = (ast.Tuple, ast.List, ast.Set)


def constant_actions(scan, mod, node):
    """The sorted Action strings of a tuple/list/set literal (or module constant / frozenset(...) of one); else None."""
    src = scan.src
    if isinstance(node, ast.Name) and node.id in src.modules[mod]["consts"]:
        return constant_actions(scan, mod, src.modules[mod]["consts"][node.id])
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):  # `areas.READER_ACTIONS`
        origin = src.modules[mod]["imports"].get(node.value.id)
        dotted = f"{origin[0]}.{origin[1]}" if origin else None
        if dotted in src.modules and node.attr in src.modules[dotted]["consts"]:
            return constant_actions(scan, dotted, src.modules[dotted]["consts"][node.attr])
        return None
    if isinstance(node, ast.Call) and _name(node.func) in {"frozenset", "set", "tuple", "list"} and len(node.args) == 1:
        return constant_actions(scan, mod, node.args[0])
    if isinstance(node, CONTAINERS):
        actions = [src.action_of(mod, element) for element in node.elts]
        return tuple(sorted(set(actions))) if actions and all(actions) else None
    return None


def _resolved(scan, mod, call):
    helper = scan._helper(mod, call)
    return (helper[0], helper[1].name) if helper else None


def _holds(scan, mod, expr, bound):
    """Clauses that must hold for `expr` to be truthy, [] for a term carrying no authority, None when not understood."""
    if isinstance(expr, ast.BoolOp):
        parts = [_holds(scan, mod, value, bound) for value in expr.values]
        if any(part is None for part in parts):
            return None
        if isinstance(expr.op, ast.And):
            return [clause for part in parts for clause in part]
        if any(not part for part in parts):
            return None  # an operand without authority can satisfy the OR for every role: not an authority contract
        if all(len(part) == 1 and part[0][0] in {"all", "any"} for part in parts):
            return [("any", tuple(sorted({a for part in parts for a in part[0][1]})))]
        return None
    if isinstance(expr, ast.Name) and expr.id in scan.env and not isinstance(scan.env[expr.id], ast.Constant):
        scan.used.add((id(scan.env), expr.id))
        return _holds(scan, mod, scan.env[expr.id], bound)
    if isinstance(expr, ast.IfExp):  # `A if flag else B` with a flag the caller bound to a constant
        flag = expr.test.id if isinstance(expr.test, ast.Name) else None
        if flag is None or not isinstance(bound.get(flag), bool):
            return None
        return _holds(scan, mod, expr.body if bound[flag] else expr.orelse, bound)
    if isinstance(expr, ast.Call):
        fn = _name(expr.func)
        resolved = _resolved(scan, mod, expr)
        if resolved in GRANT_PREDICATES:
            return [("grant", (GRANT_GATES[(resolved[0], "can_manage_grants")][0],))]
        if fn == "can" and len(expr.args) >= 2:
            action = scan._action(mod, expr.args[1], bound)
            return [("all", (action,))] if action else None
        if fn == "any" and len(expr.args) == 1 and isinstance(expr.args[0], ast.GeneratorExp):
            gen = expr.args[0]
            inner = gen.elt
            if (len(gen.generators) == 1 and isinstance(inner, ast.Call) and _name(inner.func) == "can"
                    and len(inner.args) >= 2 and isinstance(inner.args[1], ast.Name)
                    and isinstance(gen.generators[0].target, ast.Name)
                    and inner.args[1].id == gen.generators[0].target.id):
                actions = constant_actions(scan, mod, gen.generators[0].iter)
                return [("any", actions)] if actions else None
            return None
        inlined = _predicate_helper(scan, mod, expr, resolved)
        if inlined is not None:
            return inlined
        if isinstance(expr.func, ast.Name) and bound.get(expr.func.id) == "@machine":
            return [("machine", (MANAGE_MACHINES,))]
        if fn in MACHINE_PREDICATES:
            return [("machine", (MANAGE_MACHINES,))]
        return None if carries_authority(expr) else []
    return None if carries_authority(expr) else []


def _predicate_helper(scan, mod, call, resolved):
    """Clauses of a call to a repo predicate that is nothing but an ANY-of-actions test, else None (not understood).

    Two shapes, both on constant actions only: `return any(can(u, a, s) for a in CONST)` / `return can(u, A, s) or
    can(u, B, s)` (a lone return), and the finder `for a in CONST: if can(u, a, s): return a` followed by
    `return None`/`return False` (donations.read_action). Parameter-dependent bodies are not inlined."""
    if resolved is None or resolved[0] not in scan.src.modules:
        return None
    func = scan.src.modules[resolved[0]]["funcs"].get(resolved[1])
    if func is None:
        return None
    body = [n for n in func.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    saved = (scan.scope, scan.env)
    try:
        scan.scope, scan.env = func, {}
        if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None:
            found = _holds(scan, resolved[0], body[0].value, {})
            return found if found and all(kind in {"all", "any"} for kind, _a in found) else None
        if (len(body) == 2 and isinstance(body[0], ast.For) and isinstance(body[1], ast.Return)
                and isinstance(body[1].value, ast.Constant) and not body[1].value.value
                and isinstance(body[0].target, ast.Name) and len(body[0].body) == 1
                and isinstance(body[0].body[0], ast.If) and not body[0].body[0].orelse
                and len(body[0].body[0].body) == 1 and isinstance(body[0].body[0].body[0], ast.Return)):
            test = body[0].body[0].test
            if (isinstance(test, ast.Call) and _name(test.func) == "can" and len(test.args) >= 2
                    and isinstance(test.args[1], ast.Name) and test.args[1].id == body[0].target.id):
                actions = constant_actions(scan, resolved[0], body[0].iter)
                return [("any", actions)] if actions else None
        return None
    finally:
        scan.scope, scan.env = saved


def carries_authority(expr):
    """Whether `expr` asks an authority question (builtin any/all count only as bare names, never `.all()`)."""
    for n in ast.walk(expr):
        if isinstance(n, ast.Call):
            name = _name(n.func)
            if name in {"can", "require_action", "can_manage_grants"} | MACHINE_PREDICATES:
                return True
            if name in {"any", "all"} and isinstance(n.func, ast.Name):
                return True
    return False


def guard_clauses(scan, mod, stmt, bound):
    """Clauses of `if <refusal test>: <403>`, or None when the guard is not a shape this module understands."""
    if stmt.orelse or not _is_403(stmt.body):
        return None
    test = stmt.test
    refusals = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) else [test]
    out = []
    for refusal in refusals:
        if isinstance(refusal, ast.Compare) and len(refusal.ops) == 1 and isinstance(refusal.ops[0], ast.Is)                 and isinstance(refusal.comparators[0], ast.Constant) and refusal.comparators[0].value is None                 and isinstance(refusal.left, ast.Call):  # `if finder(...) is None: raise` == `if not finder(...)`
            clauses = _holds(scan, mod, refusal.left, bound)
        elif isinstance(refusal, ast.BoolOp) and isinstance(refusal.op, ast.And) and len(refusal.values) == 2                 and isinstance(refusal.values[0], ast.Name) and isinstance(bound.get(refusal.values[0].id), bool)                 and isinstance(refusal.values[1], ast.UnaryOp) and isinstance(refusal.values[1].op, ast.Not):
            # `if record and not may_record(...)`: a flag the caller bound to a constant switches the refusal on or off
            clauses = _holds(scan, mod, refusal.values[1].operand, bound) if bound[refusal.values[0].id] else []
        elif isinstance(refusal, ast.UnaryOp) and isinstance(refusal.op, ast.Not):
            clauses = _holds(scan, mod, refusal.operand, bound)
        elif carries_authority(refusal):
            return None
        else:
            clauses = []
        if clauses is None:
            return None
        out += clauses
    return out or None


def _known_permission(scan, mod, node):
    """True for a constant event permission (string, None = full manager, or a named constant); False for `False`."""
    if isinstance(node, ast.Constant):
        return node.value is None or isinstance(node.value, str)
    if isinstance(node, ast.Name):
        const = scan.src.modules[mod]["consts"].get(node.id)
        origin = scan.src.modules[mod]["imports"].get(node.id)
        return (isinstance(const, ast.Constant) and isinstance(const.value, str)) or (
            origin is not None and origin[0] == "apps.events.event_permissions")
    return isinstance(node, ast.Attribute) and _name(node.value) == "event_permissions"


def grant_clause(scan, mod, call, resolved, bound):
    """`("grant", (base,))` for a call into a resource-authority gate, None for any other helper.

    The programme command runner only asks `event_authority.require` when its `permission` is not `False`, so a call
    counts only with a constant permission keyword (member-side commands pass `permission=False`)."""
    gate = GRANT_GATES.get(resolved)
    if gate is None or resolved[1] == "can_manage_grants":
        return None
    if gate[1] == "unless:owner":
        given = {kw.arg: kw.value for kw in call.keywords}.get("owner")
        if given is not None and not (isinstance(given, ast.Constant) and given.value is False):
            return None
    if gate[1] == "permission":
        given = {kw.arg: kw.value for kw in call.keywords}.get("permission")
        if given is None or not _known_permission(scan, mod, given):
            return None
    return ("grant", (gate[0],))


def variadic_actions(scan, mod, call, bound):
    """Sorted actions of `makerspaces_for_actions(actor, A, B, *CONST)`; None when any of them is not constant."""
    found = set()
    for arg in call.args[1:]:
        if isinstance(arg, ast.Starred):
            more = constant_actions(scan, mod, arg.value)
        else:
            single = scan._action(mod, arg, bound)
            more = (single,) if single else None
        if more is None:
            return None
        found.update(more)
    return tuple(sorted(found)) or None
