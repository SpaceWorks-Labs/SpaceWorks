"""Derived applicability reasons (CENSUS-CLOSE, round 8): operations whose time use is provably inert.

Decision 558(b): an obligation is PROVEN or N/A with a reason that is TRUE for every member. These
reasons are not hand-listed. ``derive_inert`` re-reads each operation's CURRENT source on every
collection and credits it only while the premise holds; an edit that breaks the premise drops the
operation out of the result, and it reappears as an ordinary failing gap row (fingerprints are kept
by the reviewed gap rows, so a changed body also fails the inventory test).

Two mechanisms:

* ``clock-stamp``: the function's only temporal signals are clock reads (``now()``) and a name match,
  and every clock reading flows ONLY into a stored value (keyword/attribute/dict value, a plain
  return, ``isoformat``). It is never compared, subtracted, shifted, used in a lookup or handed to a
  callee positionally, so there is no boundary: the instant is recorded, not interpreted.
* ``name-only``: the scanner matched the function NAME alone and the body has no clock/date call,
  no date arithmetic, no comparison or lookup on a temporal-looking operand and no date/period
  attribute read; any callee that does time work is its own inventory row.
"""
import ast
import re
from functools import lru_cache

from tests.census.adapters import d04_delegation as delegation
from tests.census.inventory_census_D04 import TIME_CALLS, dotted

CLOCK_READS = frozenset({"now", "utcnow", "local_now"})
LOOKUP_CALLS = frozenset({"filter", "exclude", "get", "Q", "get_or_create", "update_or_create",
                          "annotate", "aggregate", "alias", "When", "Case", "F", "Exists", "Subquery"})
TEMPORAL_OPERAND = re.compile(
    r"(?:_at$|_on$|date|time|until|before|after|deadline|expir|due|period|month|year|day|hour|minute|"
    r"second|week|term|grace|window|ttl|age$|now|today|cutoff|horizon|since)", re.I)
TEMPORAL_ATTRS = frozenset({"days", "seconds", "total_seconds", "date", "year", "month", "day", "hour",
                            "minute", "weekday", "replace", "astimezone", "timestamp", "isocalendar",
                            "strftime", "microseconds", "toordinal", "fromisoformat", "combine"})
CLOCK_PARAMS = frozenset({"now", "at", "as_of", "today", "when", "current", "reference", "clock", "moment",
                          "timestamp", "ts", "instant", "asof"})
ALLOWED_SIGNALS = frozenset({"call:now", "call:utcnow", "call:local_now", "name"})


def find_function(path, key_tail):
    """The FunctionDef for ``Owner.name`` in ``path`` (lexical owners, as the inventory builds keys)."""
    tree = delegation.tree_of(path)
    found = []

    def walk(node, owners):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                chain = owners + [child.name]
                if not isinstance(child, ast.ClassDef) and ".".join(chain) == key_tail:
                    found.append(child)
                walk(child, chain)
            else:
                walk(child, owners)
    walk(tree, [])
    return found[0] if len(found) == 1 else None


def own_nodes(function):
    """Nodes of the function itself, not of nested functions/classes (matching the inventory scan)."""
    pending = list(function.body) + list(function.decorator_list)
    while pending:
        node = pending.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        pending.extend(ast.iter_child_nodes(node))


def parents_of(function):
    mapping = {}
    for node in own_nodes(function):
        for child in ast.iter_child_nodes(node):
            mapping[child] = node
    return mapping


def is_clock_call(node):
    return isinstance(node, ast.Call) and dotted(node.func).split(".")[-1] in CLOCK_READS


def _tuple_target(node, parent, parents):
    """Target element paired with ``node`` in ``a, b = (x, now())``, or None when it is not that shape."""
    assign = parents.get(parent)
    if not (isinstance(parent, ast.Tuple) and isinstance(assign, ast.Assign) and assign.value is parent
            and len(assign.targets) == 1 and isinstance(assign.targets[0], ast.Tuple)
            and len(assign.targets[0].elts) == len(parent.elts)
            and not any(isinstance(e, ast.Starred) for e in parent.elts)):
        return None
    return assign.targets[0].elts[parent.elts.index(node)]


def _forwarded(node, parent, parents, resolve):
    """The clock is handed (positionally or by keyword) to a callee that is itself an inventoried operation."""
    call = parents.get(parent) if isinstance(parent, ast.keyword) else parent
    if not isinstance(call, ast.Call) or call.func is node:
        return False
    if isinstance(parent, ast.keyword):
        if parent.arg is None or "__" in parent.arg or parent not in call.keywords:
            return False
    elif node not in call.args:
        return False
    return resolve is not None and resolve(call.func)


def _stored_only(node, parents, resolve=None):
    """True when ``node`` (a clock call or a tracked clock name) flows only into a recorded value."""
    parent = parents.get(node)
    if _forwarded(node, parent, parents, resolve):
        return True
    if isinstance(parent, ast.Tuple) and isinstance(parents.get(parent), ast.Return):
        return True
    target = _tuple_target(node, parent, parents)
    if target is not None:
        return isinstance(target, (ast.Attribute, ast.Subscript))
    if isinstance(parent, ast.keyword):
        call = parents.get(parent)
        return bool(parent.arg) and "__" not in parent.arg and parent.arg not in CLOCK_PARAMS and (
            isinstance(call, ast.Call) and dotted(call.func).split(".")[-1] not in LOOKUP_CALLS)
    if isinstance(parent, ast.Dict):
        return node in parent.values
    if isinstance(parent, (ast.Assign, ast.AnnAssign)):
        targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
        return parent.value is node and all(isinstance(t, (ast.Attribute, ast.Subscript)) for t in targets)
    if isinstance(parent, ast.Return):
        return True
    if isinstance(parent, ast.Attribute):
        grand = parents.get(parent)
        return parent.attr == "isoformat" and isinstance(grand, ast.Call) and grand.func is parent
    return False


def _default_binding(read, parent, parents):
    """``now = now or timezone.now()`` / ``now = x if y else timezone.now()``: the name carries the clock."""
    assign = parents.get(parent)
    return (isinstance(assign, ast.Assign) and assign.value is parent and len(assign.targets) == 1
            and isinstance(assign.targets[0], ast.Name))


def clock_stamp_only(function, resolve=None):
    """Every clock read in ``function`` is stored/returned and never interpreted."""
    parents = parents_of(function)
    tracked, reads = set(), []
    for node in own_nodes(function):
        if is_clock_call(node):
            reads.append(node)
    if not reads:
        return False
    for read in reads:
        parent = parents.get(read)
        if isinstance(parent, ast.Assign) and parent.value is read and len(parent.targets) == 1 \
                and isinstance(parent.targets[0], ast.Name):
            tracked.add(parent.targets[0].id)
        elif isinstance(parent, (ast.BoolOp, ast.IfExp)) and _default_binding(read, parent, parents):
            tracked.add(parents[parent].targets[0].id)
        elif not _stored_only(read, parents, resolve):
            return False
    assigned = {}
    for node in own_nodes(function):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id in tracked:
            assigned[node.id] = assigned.get(node.id, 0) + 1
    if any(count != 1 for count in assigned.values()):
        return False  # re-binding hides what the name carries
    for node in own_nodes(function):
        if isinstance(node, ast.Name) and node.id in tracked and isinstance(node.ctx, ast.Load):
            if not _stored_only(node, parents, resolve):
                return False
    return not other_temporal_work(function, allow_clock=True)


def operand_names(node):
    for item in ast.walk(node):
        if isinstance(item, (ast.Name, ast.Attribute)):
            yield dotted(item).split(".")[-1]
        elif isinstance(item, ast.keyword) and item.arg:
            yield item.arg


def other_temporal_work(function, allow_clock, allow_calls=frozenset(), skip=frozenset()):
    """Any date arithmetic, comparison, lookup, or period/date read besides a plain clock stamp.

    ``allow_calls`` / ``skip`` (round 6, ``elapsed-instant``): inventory calls and the exact nodes a reviewed premise
    has already accepted, so a premise can narrow the scan without re-implementing it."""
    for node in own_nodes(function):
        if node in skip:
            continue
        if isinstance(node, ast.Call):
            name = dotted(node.func).split(".")[-1]
            if name in TIME_CALLS and not (allow_clock and name in CLOCK_READS) and name not in allow_calls:
                return True
            if isinstance(node.func, ast.Attribute) and node.func.attr in TEMPORAL_ATTRS:
                return True
            for kw in node.keywords:
                if kw.arg and "__" in kw.arg and kw.arg.rsplit("__", 1)[1] in {"lt", "lte", "gt", "gte", "range", "date", "year", "month", "day"}:
                    return True
        if isinstance(node, ast.Attribute) and node.attr in TEMPORAL_ATTRS:
            return True
        if isinstance(node, ast.Compare):
            if any(not isinstance(o, (ast.Eq, ast.NotEq, ast.Is, ast.IsNot, ast.In, ast.NotIn)) for o in node.ops):
                if any(TEMPORAL_OPERAND.search(n) for n in operand_names(node)):
                    return True
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Div, ast.Mod)):
            if any(TEMPORAL_OPERAND.search(n) for n in operand_names(node)):
                return True
        if isinstance(node, ast.AugAssign) and any(TEMPORAL_OPERAND.search(n) for n in operand_names(node)):
            return True
    return False


def name_only(function):
    return not other_temporal_work(function, allow_clock=False)


REASONS = {
    "clock-stamp": ("Only clock reads (+ name); every reading is stored or returned verbatim, or forwarded to an "
                    "inventoried operation that owns its boundary; never compared, shifted or looked up here."),
    "name-only": ("Scanner matched the function name alone; no clock or date call, no date arithmetic, no "
                  "temporal comparison or lookup, no period/date attribute read (time work lives in callees' own rows)."),
}


def make_resolver(path, keys):
    """name/attr callee -> True when it resolves (same file top level, or ``from x import y``) to a census key."""
    tree = delegation.tree_of(path)
    local = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    imported = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            target = delegation.module_path(delegation.absolute(node, path))
            for alias in node.names:
                imported[alias.asname or alias.name] = (target, alias.name)

    def resolve(func):
        if not isinstance(func, ast.Name):
            return False
        if func.id in local:
            return path + "::" + func.id in keys
        if func.id in imported and imported[func.id][0]:
            return imported[func.id][0] + "::" + imported[func.id][1] in keys
        return False
    return resolve


def classify(operation, function, keys=frozenset()):
    signals = set(operation.signals)
    if "beat" in signals:
        return None
    if "call:timedelta" in signals and not signals - {"call:now", "call:utcnow", "call:timedelta", "name"}:
        from tests.census.adapters.d04_elapsed import REASON, elapsed_instant  # round 6 premise (own module)
        REASONS.setdefault("elapsed-instant", REASON)
        return "elapsed-instant" if elapsed_instant(function) else None
    if not signals <= ALLOWED_SIGNALS:
        return None
    if signals == {"name"}:
        return "name-only" if name_only(function) else None
    if clock_stamp_only(function, make_resolver(operation.path, keys)):
        return "clock-stamp"
    return None


@lru_cache(maxsize=1)
def _derive(operations):
    result, keys = {}, frozenset(operation.key for operation in operations)
    for operation in operations:
        if operation.key.startswith("beat::"):
            continue
        path, _, tail = operation.key.partition("::")
        function = find_function(path, tail)
        kind = classify(operation, function, keys) if function is not None else None
        if kind:
            result[operation.key] = (operation.fingerprint, REASONS[kind])
    return result


def derive_inert(operations):
    """{operation: (fingerprint, reason)} credited by a premise that holds in the CURRENT source."""
    return dict(_derive(tuple(operations)))
