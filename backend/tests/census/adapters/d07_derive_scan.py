"""The authority scanner behind `d07_derive` (split out to keep both files under the 300-line ceiling).

`Scan` walks one handler verb's source for constant-action authority calls; see `d07_derive` for the contract rules.
"""
import ast

from tests.census.adapters.d07_derive_source import (  # noqa: E402
    AUTHORITY_WORDS, BENIGN_CALLS, MUTATIONS, _name)
from tests.census.adapters.d07_derive_gates import (  # noqa: E402
    GRANT_PREDICATES, MACHINE_PREDICATES, _predicate_helper, _resolved, grant_clause, guard_clauses, variadic_actions)

SOFT_DEPTH = 3  # a conditional authority call this deep is a branch of a helper's helper: it cannot make the contract an
# ANY on its own; the runtime role matrix (every catalogue role) still refutes a contract the real gate does not match
MAX_DEPTH = 5  # helper-call depth the scan follows (was 3); each distinct (function, bindings) is scanned once


def _simple(stmts):
    """Top-level statements, descending only into `with` blocks."""
    for stmt in stmts:
        if isinstance(stmt, ast.With):
            for item in stmt.items:  # the context manager's own call (`with mutation(...)`) may be the gate
                yield ast.Expr(value=item.context_expr)
            yield from _simple(stmt.body)
        else:
            yield stmt


def _calls(node):
    return [n for n in ast.walk(node) if isinstance(n, ast.Call)]


class Scan:
    def __init__(self, src):
        self.src, self.gaps, self.memo, self.deep, self.used = src, [], {}, [], set()

    def gates(self, mod, func, bound, depth, ordered):
        """(clauses, blocked_by) for one function body under `bound` constant parameter bindings."""
        found, params = set(), {a.arg for a in func.args.args}
        callbacks = {a.arg for a in func.args.kwonlyargs} | params
        self.scope = func
        self.env = env = {}  # simple local assignments (`allowed = A if manage else B`) a later guard may name
        written, deferred = False, set()
        for stmt in _simple(func.body):
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                env[stmt.targets[0].id] = stmt.value
                if any(_name(c.func) in MACHINE_PREDICATES for c in _calls(stmt.value)):  # only a later guard may use it
                    deferred.add((id(env), stmt.targets[0].id))
                    continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue
            if isinstance(stmt, ast.If):
                clauses = self._if_gate(mod, stmt, bound)
                if clauses is not None:
                    if written and ordered:
                        self.gaps.append("gate after a write")
                    else:
                        found.update(clauses)
                    continue
                if self._narrows_only(mod, stmt):  # trims the answer: it admits and refuses nobody
                    continue
                if any(isinstance(n, ast.Call) and _name(n.func) in {"can", "require_action"} for n in ast.walk(stmt.test)):
                    (self.gaps if depth < SOFT_DEPTH else self.deep).append("conditional authority call (OR/ANY/branch)")
                continue
            for call in _calls(stmt):
                fn = _name(call.func)
                if fn == "require_action" and len(call.args) >= 2:
                    action = self._action(mod, call.args[1], bound)
                    if action is None:
                        self.gaps.append("require_action with a non-constant action")
                    elif written and ordered:
                        self.gaps.append("gate after a write")
                    else:
                        found.add(("all", (action,)))
                elif fn == "gate_local_action":  # 593: 403 for standing without the action, then the narrower lookup
                    action = self._action(mod, call.args[1], bound) if len(call.args) > 1 else None
                    if action is None:
                        self.gaps.append("gate_local_action with a non-constant action")
                    elif written and ordered:
                        self.gaps.append("gate after a write")
                    else:
                        found.add(("all", (action,)))
                elif fn in {"scope_by_action", "scope_by_action_or_local_staff", "makerspaces_for_action"}:
                    index = 1 if fn != "scope_by_action" else 1
                    action = self._action(mod, call.args[index], bound) if len(call.args) > index else None
                    chosen = None if action is not None or len(call.args) <= index else self._action_set(
                        mod, call.args[index], bound)
                    if action is not None:
                        found.add(("filter", (action,)))
                    elif chosen:  # `action = finder(...) or Action.X`: it only narrows rows by whichever of them the actor
                        pass  # holds (a gate over the same set refuses first); a FILTER clause would claim one fixed action
                    else:
                        self.gaps.append(f"{fn} with a non-constant action")
                elif fn == "scope_by_visibility_or_action":
                    pass  # widens local visibility only (its can() is the gate); never a FILTER, as the runtime recorder agrees
                elif fn == "makerspaces_for_actions" and variadic_actions(self, mod, call, bound):
                    found.add(("filter", variadic_actions(self, mod, call, bound)))
                elif fn in {"is_space_manager_identity", "effective_actions", "makerspaces_for_actions"}:
                    self.gaps.append(f"{fn} (identity/any/opaque authority)")
                elif depth < MAX_DEPTH and fn is not None:
                    helper = self._callback(call, bound) or self._helper(mod, call)
                    # The collaboration notices pick who is told; an event predicate outside a guard decides nothing.
                    if helper is not None and (helper[0] == "apps.events.collaboration_notices"
                                               or (helper[0], helper[1].name) in GRANT_PREDICATES):
                        pass
                    elif helper is not None and grant_clause(self, mod, call, (helper[0], helper[1].name), bound):
                        if written and ordered:
                            self.gaps.append("gate after a write")
                        else:
                            found.add(grant_clause(self, mod, call, (helper[0], helper[1].name), bound))
                    elif helper is not None:
                        hmod, hfunc = helper
                        args = self._binding(mod, hfunc, call, bound, hmod)
                        outer, outer_env = self.scope, self.env
                        memo_key = (id(hfunc), tuple(sorted(args.items())))
                        if memo_key not in self.memo:  # one scan per (helper, bound constants) within a verb
                            before = len(self.gaps)
                            sub, _ = self.gates(hmod, hfunc, args, depth + 1, False)
                            self.memo[memo_key] = (sub, self.gaps[before:])
                        else:
                            sub, more = self.memo[memo_key]
                            self.gaps += more
                        self.scope, self.env = outer, outer_env
                        found |= sub
                    elif (fn not in BENIGN_CALLS and any(w in fn.lower() for w in AUTHORITY_WORDS) and fn != "can"
                          and fn not in callbacks):  # a callback parameter (`authorize`) only narrows after the gate
                        self.gaps.append(f"unresolved authority call {fn}()")
                if fn in MUTATIONS and isinstance(call.func, ast.Attribute):
                    written = True
        self.gaps += [f"assigned authority result `{name}` is never used as a 403 guard"
                      for key, name in sorted(deferred - self.used)]
        return found, params

    def _action(self, mod, node, bound):
        if isinstance(node, ast.Name) and node.id in bound:
            return bound[node.id]
        if isinstance(node, (ast.Name, ast.Attribute)) and _name(node) in MACHINE_PREDICATES:
            return "@machine"  # a machine-tier predicate handed to a helper that calls it as its gate
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in {"self", "cls"}:
            found = self.class_consts.get(node.attr)  # a class attribute such as `required_action = Action.X`
            return self.src.action_of(found[0], found[1]) if found else None
        return self.src.action_of(mod, node)

    def _narrows_only(self, mod, stmt):
        """`row.attr = []` under any test, or `return []` under `not <event/booking predicate>` (the buttons offered)."""
        def empty(node):
            return isinstance(node, (ast.List, ast.Tuple)) and not node.elts
        if stmt.orelse or len(stmt.body) != 1:
            return False
        line, test = stmt.body[0], stmt.test
        if isinstance(line, ast.Assign):
            return empty(line.value) and all(isinstance(target, ast.Attribute) for target in line.targets)
        return (isinstance(line, ast.Return) and empty(line.value) and isinstance(test, ast.UnaryOp)
                and isinstance(test.operand, ast.Call) and _resolved(self, mod, test.operand) in GRANT_PREDICATES)

    def _function(self, mod, node):
        """`("@func", module, name)` for a repo function handed over by name (only as `gate=`, e.g. `gate=sponsor_money_space`), else None."""
        found = self.src.resolve_func(mod, node.id) if isinstance(node, ast.Name) else None
        return ("@func", found[0], found[1].name) if found else None

    def _callback(self, call, bound):
        """The function a call through a bound parameter runs (`gate(...)` inside `_row(..., gate=staff_space)`)."""
        value = bound.get(call.func.id) if isinstance(call.func, ast.Name) else None
        if isinstance(value, tuple) and value[0] == "@func":
            return value[1], self.src.modules[value[1]]["funcs"][value[2]]
        return None

    def _action_set(self, mod, node, bound, depth=0):
        """Sorted constant actions an action-valued expression can take: a constant, a local assigned one, `a or b`, or an
        ANY-of finder/predicate helper (donations.read_action); None when any part is not understood."""
        one = self._action(mod, node, bound)
        if one:
            return (one,)
        if depth > 3:
            return None
        if isinstance(node, ast.Name) and node.id in self.env and not isinstance(self.env[node.id], ast.Constant):
            return self._action_set(mod, self.env[node.id], bound, depth + 1)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            parts = [self._action_set(mod, value, bound, depth + 1) for value in node.values]
            return tuple(sorted({a for part in parts for a in part})) if all(parts) else None
        if isinstance(node, ast.Call):
            clauses = _predicate_helper(self, mod, node, _resolved(self, mod, node))
            if clauses and len(clauses) == 1 and clauses[0][0] == "any":
                return clauses[0][1]
        return None

    def _if_gate(self, mod, stmt, bound):
        return guard_clauses(self, mod, stmt, bound)

    def _helper(self, mod, call):
        fn = call.func
        if isinstance(fn, ast.Name):
            return self.src.resolve_func(mod, fn.id, self.scope)
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Call) and _name(fn.value.func) == "super":
            return self.super_next(fn.attr, self.scope)  # the next definition up the repo MRO
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
            if fn.value.id == "self":
                return self.current_method(fn.attr)
            return self.src.resolve_module_func(mod, fn.value.id, fn.attr, self.scope)  # `alias.func(...)`
        return None

    current_method = staticmethod(lambda name: None)
    super_next = staticmethod(lambda name, func: None)
    scope = None
    class_consts = {}
    env = {}
    used = set()

    def _binding(self, mod, func, call, bound, hmod=None):
        names = [a.arg for a in func.args.args]
        names = names[1:] if names and names[0] in {"self", "cls"} else names
        out = {}
        for name, arg in zip(names, call.args):
            value = self._action(mod, arg, bound)
            if value is not None:
                out[name] = value
            elif isinstance(arg, ast.Constant) and isinstance(arg.value, bool):
                out[name] = arg.value
        for kw in call.keywords:
            value = self._action(mod, kw.value, bound) if kw.arg else None
            if value is None and kw.arg == "gate":
                value = self._function(mod, kw.value)
            if value is not None:
                out[kw.arg] = value
            elif kw.arg and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, bool):
                out[kw.arg] = kw.value.value
        supplied = set(names[:len(call.args)]) | {kw.arg for kw in call.keywords}
        positional = func.args.args[len(func.args.args) - len(func.args.defaults):]
        defaults = list(zip(positional, func.args.defaults)) + [
            (a, d) for a, d in zip(func.args.kwonlyargs, func.args.kw_defaults) if d is not None]
        for arg, default in defaults:  # a parameter the call leaves out keeps its constant default (`action=Action.X`)
            value = self.src.action_of(hmod or mod, default)
            if value is None and arg.arg == "gate":
                value = self._function(hmod or mod, default)
            if arg.arg not in supplied and value:
                out[arg.arg] = value
        return out
