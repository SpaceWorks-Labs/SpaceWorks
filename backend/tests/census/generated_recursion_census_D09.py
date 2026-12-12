"""Structural finiteness proofs for the two recursive owning helpers on D09 plan paths.

A proof is derived from the CURRENT source of the helper on every collection (never a stored
verdict): the call set, the shape of each recursive call and the strictly-shrinking measure
are all re-read, so any edit that adds an effect or changes the recursion refuses again with
a named SourceGap. Helpers listed in RECURSION_PROOFS keep their hand-written proof; any other recursive helper is admitted only by
the generic structural proof in generated_structure_census_D09, else it keeps the original "needs a finite
invocation proof" refusal.
"""
import ast

from tests.census.generated_source_census_D11 import SourceGap, tree


def need(condition, message):
    if not condition:
        raise SourceGap(message)


def walk(node, parents=()):
    yield node, parents
    for child in ast.iter_child_nodes(node):
        yield from walk(child, (*parents, node))


def parameters(fn):
    return [item.arg for item in fn.args.args]


def only_calls(fn, allowed):
    """No call outside the reviewed pure set: a new call is a new, unreviewed effect."""
    found = {ast.unparse(node.func) for node, _parents in walk(fn) if isinstance(node, ast.Call)}
    need(found <= allowed, f"{fn.name}: unreviewed call(s) {sorted(found - allowed)} in a recursive helper")


def recursive_calls(fn):
    return [(node, parents) for node, parents in walk(fn)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == fn.name]


def never_rebound(fn, names):
    for node, _parents in walk(fn):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        elif isinstance(node, ast.NamedExpr):
            targets = [node.target]
        for target in targets:
            for part in ast.walk(target):
                if isinstance(part, ast.Name):
                    need(part.id not in names, f"{fn.name}: recursion measure {part.id} is rebound")
        need(not isinstance(node, (ast.Global, ast.Nonlocal)), f"{fn.name}: global/nonlocal state in a recursive helper")


def prove_text_tree(function, fn):
    """Each call receives one element of the container its parent holds: a strictly smaller JSON subtree."""
    need(parameters(fn) == ["value"], f"{fn.name}: signature drift")
    only_calls(fn, {"isinstance", "any", "unicodedata.category", "s.ValidationError", "gettext", "validate_text_tree",
                    "value.values"})
    never_rebound(fn, {"value", "child"})
    calls = recursive_calls(fn)
    need(len(calls) == 2, f"{fn.name}: expected exactly two recursive calls, found {len(calls)}")
    shapes = set()
    for call, parents in calls:
        need(len(call.args) == 1 and not call.keywords and isinstance(call.args[0], ast.Name),
             f"{fn.name}: recursive call must pass exactly one loop variable")
        loops = [item for item in parents if isinstance(item, ast.For)]
        need(len(loops) == 1 and isinstance(loops[0].target, ast.Name) and loops[0].target.id == call.args[0].id,
             f"{fn.name}: recursive call must be driven by one for-loop over the container")
        guards = [item for item in parents if isinstance(item, ast.If)]
        need(guards and loops[0] in guards[-1].body, f"{fn.name}: recursive loop must sit in the type guard body")
        shapes.add((ast.unparse(guards[-1].test), ast.unparse(loops[0].iter)))
    need(shapes == {("isinstance(value, dict)", "value.values()"), ("isinstance(value, list)", "value")},
         f"{fn.name}: recursion no longer walks dict values / list items only: {sorted(shapes)}")


def prove_feature_chain(function, fn):
    """Each call moves to a feature this key depends on; finite because that relation is acyclic (checked live)."""
    need(parameters(fn) == ["makerspace", "key"], f"{fn.name}: signature drift")
    only_calls(fn, {"set", "canonical_module_keys", "FEATURES.get", "runtime_active", "module_available",
                    "all", "configuration_feature_enabled"})
    never_rebound(fn, {"makerspace", "key", "feature"})
    calls = recursive_calls(fn)
    need(len(calls) == 3, f"{fn.name}: expected three recursive calls, found {len(calls)}")
    literal_edges, loop_edges = [], 0
    for call, parents in calls:
        need(len(call.args) == 2 and not call.keywords and isinstance(call.args[0], ast.Name)
             and call.args[0].id == "makerspace", f"{fn.name}: recursion must keep the same makerspace")
        second = call.args[1]
        if isinstance(second, ast.Constant) and isinstance(second.value, str):
            guard = next((item for item in reversed(parents) if isinstance(item, ast.If)), None)
            need(guard is not None and isinstance(guard.test, ast.BoolOp) and isinstance(guard.test.op, ast.And)
                 and len(guard.test.values) == 2, f"{fn.name}: literal recursion must be guarded")
            first = guard.test.values[0]
            need(isinstance(first, ast.Compare) and isinstance(first.left, ast.Name) and first.left.id == "key"
                 and len(first.ops) == 1, f"{fn.name}: literal recursion guard must test the key")
            if isinstance(first.ops[0], ast.In):
                need(ast.unparse(first.comparators[0]) == "LOAN_FEATURES", f"{fn.name}: guard set drift")
                literal_edges.append(("loans", second.value))
            else:
                need(isinstance(first.ops[0], ast.Eq) and isinstance(first.comparators[0], ast.Constant),
                     f"{fn.name}: guard comparison drift")
                literal_edges.append((first.comparators[0].value, second.value))
        else:
            need(isinstance(second, ast.Name) and second.id == "feature", f"{fn.name}: recursion argument drift")
            loops = [gen for item in parents if isinstance(item, ast.GeneratorExp) for gen in item.generators]
            need(len(loops) == 1 and ast.unparse(loops[0].iter) == "definition.requires_features"
                 and isinstance(loops[0].target, ast.Name) and loops[0].target.id == "feature",
                 f"{fn.name}: dependency recursion must iterate definition.requires_features")
            loop_edges += 1
    need(loop_edges == 1 and len(literal_edges) == 2, f"{fn.name}: recursion edge set drift")
    scope = function.__globals__
    features, loans = scope["FEATURES"], scope["LOAN_FEATURES"]
    edges = {name: set(getattr(definition, "requires_features", ()) or ()) for name, definition in features.items()}
    for source, target in literal_edges:
        for name in (loans if source == "loans" else (source,)):
            edges.setdefault(name, set()).add(target)
    state = {}
    for start in list(edges):
        if start in state:
            continue
        stack = [(start, iter(sorted(edges.get(start, ()))))]
        state.setdefault(start, 1)
        while stack:
            node, children = stack[-1]
            for child in children:
                need(state.get(child) != 1, f"{fn.name}: feature dependency cycle through {child!r} (recursion unbounded)")
                if child not in state:
                    state[child] = 1
                    stack.append((child, iter(sorted(edges.get(child, ())))))
                    break
            else:
                state[node] = 2
                stack.pop()


def sender_cycle(function, fn):
    from tests.census.generated_sender_recursion_census_D09 import prove_sender_key
    prove_sender_key(function, fn)


RECURSION_PROOFS = {
    ("apps.makerspaces.public_page_contract", "validate_text_tree"): prove_text_tree,
    ("apps.makerspaces.capability_eligibility", "configuration_feature_enabled"): prove_feature_chain,
    ("apps.integrations.notification_sender", "configuration_sender_key"): sender_cycle,
    ("apps.integrations.notification_sender", "canonical_sender"): sender_cycle,
    ("apps.integrations.notification_sender", "sms_sender"): sender_cycle,
    ("apps.integrations.messaging.resolver", "resolve_sender"): sender_cycle,
}


def finite_recursion(function):
    """True when a reviewed proof holds for the current source; SourceGap if a reviewed helper drifted."""
    proof = RECURSION_PROOFS.get((function.__module__, function.__name__))
    if proof is None:
        # No hand-written proof: the generic structural proof (pure tree walker whose every recursive call
        # descends into a part of its own measure parameter) is re-derived from the source, else refused.
        from tests.census.generated_structure_census_D09 import Refused, prove
        try:
            prove(function)
        except Refused:
            return False
        return True
    proof(function, tree(function))
    return True
