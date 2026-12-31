"""AST guard for deployment-wide jobs that take a source gate per tenant."""

import ast

from .gate_policy import FANOUT_GATE_PARTICIPANTS
from .gate_policy_programme import MULTI_SCOPE_BOUNDARIES
from .source_gate_ast import APPS_DIR, all_functions, parents


# These callbacks receive one specific row from a sweep and record its failure
# only if the same tenant remains writable.
SINGLE_TENANT_FAILURE_CALLBACKS = frozenset({
    "apps.shop.tasks._record_sweep_failure",
    "apps.hardware_requests.services_return_reminders._move_back",
})


def validate_fanout_gate_coverage(
    apps_dir=APPS_DIR, *, participants=FANOUT_GATE_PARTICIPANTS, error_class=AssertionError
):
    """Require tenant loops to use the skip-and-count boundary, never a raw gate."""
    functions = all_functions(apps_dir)
    if apps_dir == APPS_DIR:
        stale_boundaries = MULTI_SCOPE_BOUNDARIES - set(functions)
        if stale_boundaries:
            raise error_class(f"stale command scope boundary: {sorted(stale_boundaries)}")
    declared = set(participants)
    stale = declared - set(functions)
    if stale:
        raise error_class(f"stale fan-out gate participation: {sorted(stale)}")

    helper_callers = {
        target
        for target, node in functions.items()
        if _calls_named(node, "fanout_tenant_write")
    }
    if helper_callers != declared:
        raise error_class(
            "fan-out gate participant registry drifted; "
            f"missing={sorted(helper_callers - declared)}, "
            f"stale={sorted(declared - helper_callers)}"
        )

    unsafe = []
    unsafe_helper_usage = []
    for target, function in functions.items():
        parent_map = parents(function)
        for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
            name = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
            if name == "fanout_tenant_write":
                in_loop = _has_loop_parent(call, parent_map, function)
                if not ((in_loop and _checks_admission(call, parent_map, in_loop=True))
                        or (target in SINGLE_TENANT_FAILURE_CALLBACKS
                            and _checks_admission(call, parent_map, in_loop=False))):
                    unsafe_helper_usage.append(target)
                continue
            if name not in {"boundary_tenant_write", "tenant_write"}:
                continue
            if _has_loop_parent(call, parent_map, function):
                if target in MULTI_SCOPE_BOUNDARIES and _scope_setup_only(call, parent_map):
                    continue
                unsafe.append(target)
                break
    if unsafe:
        raise error_class(
            f"tenant fan-outs bypass skip-and-count gate boundary: {sorted(unsafe)}"
        )
    if unsafe_helper_usage:
        raise error_class(
            "tenant fan-outs ignore the frozen-tenant skip signal: "
            f"{sorted(unsafe_helper_usage)}"
        )
    return frozenset(helper_callers)


def _scope_setup_only(call, parents):
    """Only registering a boundary in ExitStack is admitted; no writes occur in the loop."""
    enclosing = parents.get(call)
    statement = parents.get(enclosing)
    loop = parents.get(statement)
    return (
        isinstance(enclosing, ast.Call)
        and isinstance(enclosing.func, ast.Attribute)
        and enclosing.func.attr == "enter_context"
        and enclosing.args == [call] and not enclosing.keywords
        and isinstance(statement, ast.Expr)
        and isinstance(loop, ast.For) and loop.body == [statement] and not loop.orelse
    )


def _calls_named(node, name):
    return any(
        isinstance(item, ast.Call)
        and (getattr(item.func, "id", None) or getattr(item.func, "attr", None)) == name
        for item in ast.walk(node)
    )


def _has_loop_parent(node, parent_map, function):
    current = node
    while current in parent_map:
        current = parent_map[current]
        if isinstance(current, (ast.For, ast.AsyncFor)):
            return True
        if current is function:
            return False
    return False


def _checks_admission(call, parent_map, *, in_loop):
    with_item = parent_map.get(call)
    with_node = parent_map.get(with_item)
    if not isinstance(with_item, ast.withitem) or not isinstance(with_node, ast.With):
        return False
    variable = with_item.optional_vars
    if not isinstance(variable, ast.Name) or not with_node.body:
        return False
    first = with_node.body[0]
    if len(with_node.body) == 1 and isinstance(first, ast.If) and not first.orelse:
        test = first.test
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
            test = test.values[0]
        if isinstance(test, ast.Name) and test.id == variable.id:
            return True
    return (
        in_loop
        and isinstance(first, ast.If)
        and isinstance(first.test, ast.UnaryOp)
        and isinstance(first.test.op, ast.Not)
        and isinstance(first.test.operand, ast.Name)
        and first.test.operand.id == variable.id
        and not first.orelse
        and len(first.body) == 1
        and isinstance(first.body[0], ast.Continue)
    )
