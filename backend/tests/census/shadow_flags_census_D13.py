"""Round 26 (lane f): one more earlier-guard shape that `shadow_census_D13` follows, kept strict.

A guard under a flag parameter. `if reimbursement: require_module(space, "x")` ahead of a later line that is itself under
   `if reimbursement:`: whenever the later line runs the flag is true, so the guard ran first. Followed only when
   * the guard is the ONLY statement of an `if <name>:` with no else, and `<name>` is a parameter of the function that
     holds it that nothing in that function rebinds (no assignment, `del`, loop target...);
   * the target line sits in the body of an `if <same name>:`;
   * a nested function (`def revalidate(fresh)` inside `command`) is covered through the statements that precede its
     `def` in the enclosing function, because the closure cannot be called before its `def` has run; the closure itself
     must not take the flag as its own parameter.
   `shadow_cycle` additionally requires the guard line to have EXECUTED in the off phase for these guards.
Anything else (a flag that is rebound, a different flag, a flag that is not a parameter) yields no guard, so the line stays
"direct" and must run in the off phase.
"""
import ast

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _holds(node, line):
    return node.lineno <= line <= (node.end_lineno or node.lineno)


def _path(definition, line):
    """[(block, statement)] from the function body down to the statement holding `line` (same descent as the AST guards)."""
    path, block = [], definition.body
    while True:
        statement = next((s for s in block if _holds(s, line)), None)
        if statement is None:
            return path
        path.append((block, statement))
        inner = [c for field in ('body', 'orelse', 'finalbody') for c in [getattr(statement, field, None)]
                 if isinstance(c, list) and any(_holds(s, line) for s in c)]
        if not inner:
            return path
        block = inner[0]


def _flags(path, line):
    return {s.test.id for _, s in path if isinstance(s, ast.If) and isinstance(s.test, ast.Name)
            and any(_holds(c, line) for c in s.body)}


def _flag_guard(statement):
    """(flag, guard line, kind, key) for `if flag: <one literal guard>`, else None."""
    from tests.census.shadow_census_D13 import _guard
    if (isinstance(statement, ast.If) and isinstance(statement.test, ast.Name) and len(statement.body) == 1
            and not statement.orelse):
        guard = _guard(statement.body[0])
        if guard:
            return statement.test.id, statement.body[0].lineno, *guard
    return None


def _is_fixed_parameter(function, name):
    params = {a.arg for a in (*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs)}
    rebound = any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))
                  for n in ast.walk(function))
    return name in params and not rebound


def _enclosing_function(tree, definition):
    parents = [n for n in ast.walk(tree) if isinstance(n, FUNCTIONS) and n is not definition
               and n.lineno < definition.lineno and (n.end_lineno or 0) >= (definition.end_lineno or 0)
               and any(child is definition for child in ast.walk(n))]
    return max(parents, key=lambda n: n.lineno, default=None)


def _rows(owner, at, flags):
    path, found = _path(owner, at), []
    for block, statement in path:
        for sibling in block:
            if sibling is statement:
                break
            row = _flag_guard(sibling)
            if row and row[0] in flags and _is_fixed_parameter(owner, row[0]):
                found.append(row[1:])
    return found


def flag_guards(tree, definition, line):
    """[(guard line, kind, key)] of flag-parameter guards that must have run before `line`."""
    flags = _flags(_path(definition, line), line)
    if not flags:
        return []
    found = _rows(definition, line, flags)
    parent = _enclosing_function(tree, definition)
    if parent is not None:
        own = {a.arg for a in (*definition.args.posonlyargs, *definition.args.args, *definition.args.kwonlyargs)}
        found += _rows(parent, definition.lineno, flags - own)
    return found

