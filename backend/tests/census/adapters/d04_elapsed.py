"""Round 6 derived premise ``elapsed-instant``: an operation whose only time work is ABSOLUTE-duration arithmetic.

Round-6 REVIEW tightening: the shape alone is not enough, because ``now + timedelta`` is exactly how an expiry, retry,
lease, grace window or ETA is WRITTEN, and a written deadline needs a boundary proof ("recording a timestamp alone never
discharges scheduling/deadline side effects"). So every shifted instant must also be stored into a field that is not
deadline-named and that no product module compares by ordering or ``__lt/lte/gt/gte/range`` (``compared_fields``, re-read
from the source each collection). A return value, a local, a pass-through argument or no shift at all is not provable here.

The function reads the clock and adds / subtracts ``timedelta`` values of sub-day units (or a literal of at most 14
days) to an instant, and nothing else: no comparison, no lookup, no ``.date()`` / local-day / month / year read, no
date-typed operand. An elapsed duration added to an aware instant is the same number of absolute seconds in every
zone, across DST, month ends, leap days and year ends, and it never names a tenant day, so there is no calendar
boundary to prove and no implicit-UTC tenant day (decision 627) to misread. Anything that adds a month-sized or
parameter-sized number of DAYS, touches a date, or compares stays out and remains a gap row. Re-derived on every
collection by ``d04_recordonly.classify``; an edit that breaks the premise drops the row back to a gap.
"""
import ast
import re
from functools import lru_cache
from pathlib import Path

from tests.census.adapters import d04_recordonly as base

APPS = Path(__file__).resolve().parents[3] / "apps"
ORDERING = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
LOOKUP_OPS = frozenset({"lt", "lte", "gt", "gte", "range"})
# A written instant named like one of these is a deadline / expiry / schedule whatever else reads it (response bodies,
# raw SQL, clients): it needs a boundary proof, so it can never be pure bookkeeping.
DEADLINE_NAME = re.compile(r"(expir|until|due|deadline|retry|next|eta|estimat|valid|lease|claim|not_before|cutoff|"
                           r"closes|ends|starts|trigger|schedul|ttl|grace|window|mute|reopen|retain|burn)", re.I)

SUBDAY = frozenset({"seconds", "minutes", "hours", "milliseconds", "microseconds"})
MAX_LITERAL_DAYS = 14
DATE_LIKE = re.compile(r"(date|today|day|_on$|month|year|week)", re.I)
INSTANT_NAME = re.compile(r"(^now$|^at$|_at$|^when$|^moment$|^instant$|^until$|^since$|^cutoff$|^as_of$|_until$)")
SIGNALS = frozenset({"call:now", "call:utcnow", "call:timedelta", "name"})


def _bounded_delta(call):
    if call.args:
        return False
    for keyword in call.keywords:
        if keyword.arg in SUBDAY:
            continue
        value = keyword.value
        if not (keyword.arg == "days" and isinstance(value, ast.Constant) and isinstance(value.value, (int, float))
                and not isinstance(value.value, bool) and 0 <= value.value <= MAX_LITERAL_DAYS):
            return False
    return bool(call.keywords)


def _delta(node):
    return isinstance(node, ast.Call) and base.dotted(node.func).split(".")[-1] == "timedelta"


def _instant(node):
    """The other operand is an instant: a clock read or an ``*_at`` / ``now`` style name."""
    if base.is_clock_call(node):
        return True
    if isinstance(node, (ast.Name, ast.Attribute)):  # a stored/aware instant, never a naive wall-clock ``midnight``
        return bool(INSTANT_NAME.search(base.dotted(node).split(".")[-1])) and not DATE_LIKE.search(
            base.dotted(node).split(".")[-1])
    return False


CALENDAR_WORDS = re.compile(r"(calendar|local|day|month|year|period|range|zone|tz|week|interval|window|bound|grain|"
                            r"bucket|schedule|renew|term|cycle|cadence)", re.I)


def _simple(function):
    """No ordering comparison and no calendar-flavoured call or function name anywhere (loops are irrelevant: each timedelta is checked)."""
    for node in base.own_nodes(function):
        if isinstance(node, ast.Compare) and any(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in node.ops):
            return False
        if isinstance(node, ast.Call) and CALENDAR_WORDS.search(base.dotted(node.func).split(".")[-1]):
            return False
    return not CALENDAR_WORDS.search(function.name.rsplit(".", 1)[-1])


def _terminal_name(node):
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
        return node.slice.value
    return None


def _lookup_field(name):
    parts = name.split("__")
    return parts[-2] if len(parts) > 1 and parts[-1] in LOOKUP_OPS else None


@lru_cache(maxsize=1)
def compared_fields():
    """Every field/variable name that ANY product module compares by ordering or filters with ``__lt/lte/gt/gte/range``.

    Re-read from the source on each collection (one file parsed at a time). A written instant whose field is in this set
    is read against another instant elsewhere, so it is a deadline, not a stamp."""
    found = set()
    for path in sorted(APPS.rglob("*.py")):
        if "migrations" in path.parts or "tests" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare) and any(isinstance(o, ORDERING) for o in node.ops):
                found.update(n for n in map(_terminal_name, [node.left, *node.comparators]) if n)
            elif isinstance(node, ast.keyword) and node.arg and _lookup_field(node.arg):
                found.add(_lookup_field(node.arg))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 400:
                if _lookup_field(node.value):
                    found.add(_lookup_field(node.value))
                found.update(re.findall(r"\b(\w+)\s*(?:<=|>=|<|>)\s*(?:now|%s|NOW|CURRENT)", node.value))
        del tree
    return frozenset(found)


def _sink(node, parents):
    """The stored field name the instant flows into, or None when it flows anywhere we cannot name (return, local, call)."""
    child = node
    parent = parents.get(child)
    while isinstance(parent, (ast.IfExp, ast.BoolOp)) or (
            isinstance(parent, ast.Call) and child in parent.args and base.dotted(parent.func).split(".")[-1] in {"min", "max"}):
        child, parent = parent, parents.get(parent)
    if isinstance(parent, ast.keyword):
        return parent.arg
    if isinstance(parent, ast.Assign) and parent.value is child and len(parent.targets) == 1 \
            and isinstance(parent.targets[0], (ast.Attribute, ast.Subscript)):
        return _terminal_name(parent.targets[0])
    if isinstance(parent, ast.Dict) and child in parent.values:
        key = parent.keys[parent.values.index(child)]
        return key.value if isinstance(key, ast.Constant) and isinstance(key.value, str) else None
    return None


def _bookkeeping(function, accepted):
    """Round-6 review: every ``instant +/- timedelta`` must be stored into a field that is not deadline-named and that no
    product module compares. No accepted shift, or one that is returned / bound to a local / passed on, is not provable here."""
    if not accepted:
        return False
    parents, compared = base.parents_of(function), compared_fields()
    for node in accepted:
        name = _sink(node, parents)
        if not name or DEADLINE_NAME.search(name) or name in compared:
            return False
    return True


def elapsed_instant(function):
    if not _simple(function):
        return False
    deltas = [n for n in base.own_nodes(function) if _delta(n)]
    if not deltas or not all(_bounded_delta(call) for call in deltas):
        return False
    accepted = set()
    for node in base.own_nodes(function):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            left, right = node.left, node.right
            if (_delta(right) and _instant(left)) or (_delta(left) and _instant(right) and isinstance(node.op, ast.Add)):
                accepted.add(node)
    if base.other_temporal_work(function, allow_clock=True, allow_calls=frozenset({"timedelta"}), skip=frozenset(accepted)):
        return False
    return _bookkeeping(function, accepted)


REASON = ("Only clock reads and elapsed-duration arithmetic: sub-day (or literal <= 14 day) timedelta values added to "
          "or subtracted from an instant, no comparison, lookup, date conversion or local-day/month/year read. "
          "Absolute seconds are identical across DST, month end, leap day and year end and name no tenant day.")
