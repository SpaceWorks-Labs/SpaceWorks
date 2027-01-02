"""Source-only derivation of D04 calendar-site reviews (never imports product code).

A site is exempted ONLY when its own data flow proves one of these classes, re-derived from the
current source on every run (a code change that stops matching falls back to an unreviewed gap):

* ``zone_from_configuration``  ZoneInfo(<configured timezone attribute / constant / settings.TIME_ZONE>):
                               zone resolution only; no calendar day is computed at this call.
* ``explicit_zone_day``        ``<instant>.astimezone(<explicit zone>).date()``: the instant is converted
                               to a named zone BEFORE the day is read.
* ``explicit_utc_day``         the same with the UTC constant: an explicit UTC accounting day, never an
                               implicit/current-zone guess.
* ``converted_local_name``     ``local.date()`` where ``local`` is bound in the same function from an
                               explicit-zone conversion (astimezone/to_local/localtime(x, zone)).
* ``trunc_bucket_date``        ``row['period'].date()`` style reads of a bucket produced by TruncDay/
                               TruncWeek/TruncMonth/period_expression in the same module: the date is
                               read in the bucket's own zone (the zone choice is reviewed at the Trunc).
* ``explicit_zone_localtime``  ``timezone.localtime(x, zone)`` / ``localdate(x, zone)`` with an explicit
                               zone argument: not the implicit current timezone.
* ``converted_local_call``     ``<explicit-zone conversion>.date()`` read straight off the conversion call
                               (``localtime(x, zone).date()``, ``to_local(space, x).date()``).
* ``parsed_calendar_string``   ``datetime.strptime(text, fmt).date()``: a typed calendar date, not an instant.
* ``override_zone_localtime``  implicit ``localtime(x)`` lexically inside ``with timezone.override(<configured
                               timezone>)``: the current zone is the configured one for exactly that block.

``explicit_zone_day`` also accepts a zone bound from a module-level function whose every return is an explicit
ZoneInfo of configured data, and ``ZoneInfo(mapping.get(key) or <configured fallback>)`` is a configured zone.

Implicit current-timezone calls (``localtime(x)``, ``localdate()``, ``now().date()``, ``date.today()``)
are never derived; they stay as reviewed gaps/defects.
"""
import ast
from functools import lru_cache

from tests.census.inventory_census_D04 import BACKEND

TZ_ATTRS = {"timezone", "timezone_name", "event_timezone_name", "tz", "tz_name", "TIME_ZONE"}
UTC_NAMES = {"UTC", "utc", "datetime_timezone.utc", "timezone.utc", "dt_timezone.utc", "datetime.UTC"}
BUCKET_NAMES = {"period", "report_period", "day", "bucket"}
TRUNC = {"TruncDay", "TruncWeek", "TruncMonth", "period_expression"}


@lru_cache(maxsize=None)
def _tree(path):
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    return tree, parents


def _call(site, loaded=None):
    tree, parents = loaded or _tree(site.path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.lineno == site.line and ast.unparse(node) == site.expression:
            owner = node
            while owner in parents and not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
                owner = parents[owner]
            return node, owner if isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)) else tree, tree
    return None, None, tree


def _configured(expr):
    if isinstance(expr, ast.Constant):
        return isinstance(expr.value, str)
    if isinstance(expr, ast.Attribute):
        return expr.attr in TZ_ATTRS
    if isinstance(expr, ast.Subscript):
        return isinstance(expr.slice, ast.Constant) and expr.slice.value in TZ_ATTRS
    if isinstance(expr, ast.BoolOp):
        return all(_configured(v) or _mapping_get(v) for v in expr.values) and _configured(expr.values[-1])
    if isinstance(expr, ast.IfExp):
        return _configured(expr.body) and _configured(expr.orelse)
    return False


def _mapping_get(expr):
    """``zones.get(space_id)``: a per-space zone looked up from a mapping; the BoolOp's last operand is the fallback."""
    return (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "get")


def _zone_call(expr):
    return (isinstance(expr, ast.Call) and ast.unparse(expr.func).split(".")[-1] == "ZoneInfo"
            and len(expr.args) == 1 and _configured(expr.args[0]))


_MODULE = None  # the module tree of the site being derived (set by derive; derivation is single-threaded)


def _zone_function(name):
    """A module-level function whose every return is an explicit zone of configured data."""
    if _MODULE is None:
        return False
    for node in _MODULE.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            returns = [n.value for n in ast.walk(node) if isinstance(n, ast.Return) and n.value is not None]
            return bool(returns) and all(_zone_value(v) for v in returns)
    return False


def _zone_value(expr):
    if isinstance(expr, ast.IfExp):
        return _zone_value(expr.body) and _zone_value(expr.orelse)
    return _zone_call(expr)


def _bindings(owner, name):
    """Every value bound to ``name`` in the function, including element-wise tuple unpacking
    (``start, end = a, b`` binds ``start`` to ``a``); an opaque unpack binds nothing derivable."""
    values = []
    for n in ast.walk(owner):
        if not isinstance(n, ast.Assign) or n.value is None:
            continue
        for target in n.targets:
            if isinstance(target, ast.Name) and target.id == name:
                values.append(n.value)
            elif isinstance(target, ast.Tuple) and isinstance(n.value, ast.Tuple)                     and len(target.elts) == len(n.value.elts) and not any(isinstance(e, ast.Starred) for e in target.elts):
                values.extend(v for t, v in zip(target.elts, n.value.elts) if isinstance(t, ast.Name) and t.id == name)
            elif isinstance(target, ast.Tuple) and any(isinstance(t, ast.Name) and t.id == name for t in target.elts):
                values.append(n.value)  # opaque unpack: never an explicit-zone conversion
    return values


def _explicit_zone(expr, owner):
    if _zone_call(expr):
        return "zone"
    if ast.unparse(expr) in UTC_NAMES:
        return "utc"
    if isinstance(expr, ast.Call) and ast.unparse(expr.func) == "timezone.get_default_timezone":
        return "zone"
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and _zone_function(expr.func.id):
        return "zone"
    if isinstance(expr, ast.Name):
        values = _bindings(owner, expr.id)
        kinds = {_explicit_zone(v, owner) for v in values} if values else {None}
        return kinds.pop() if len(kinds) == 1 else None
    return None


def _converted(expr, owner):
    """expr is an explicit-zone conversion: x.astimezone(Z), to_local(..), localtime(x, Z)."""
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "astimezone":
        return bool(expr.args) and _explicit_zone(expr.args[0], owner) is not None
    if isinstance(expr, ast.Call) and ast.unparse(expr.func).split(".")[-1] == "to_local":
        return True
    if isinstance(expr, ast.Call) and ast.unparse(expr.func) in {"timezone.localtime", "localtime"}:
        return len(expr.args) > 1 or any(k.arg in {"timezone", "tz"} for k in expr.keywords)
    return False


def _zoned_trunc(tree):
    """The module builds its buckets with an explicit zone (tzinfo= / makerspace=), never the implicit one."""
    return any(isinstance(n, ast.Call) and ast.unparse(n.func).split(".")[-1] in TRUNC
               and any(k.arg in {"tzinfo", "makerspace"} for k in n.keywords) for n in ast.walk(tree)) or any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "trunc"
        and any(k.arg == "tzinfo" for k in n.keywords) for n in ast.walk(tree))


def derive(site, source=None):
    """Return (class, reason) when the site's own flow proves it, else None.

    ``source`` (parsed module text) lets regression tests classify synthetic code.
    """
    global _MODULE
    loaded = None
    if source is not None:
        tree = ast.parse(source)
        loaded = tree, {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    node, owner, tree = _call(site, loaded)
    _MODULE = tree
    if node is None:
        return None
    parents = (loaded or _tree(site.path))[1]
    if site.kind == "zone-construction":
        if _zone_call(node):
            return ("zone_from_configuration",
                    "Zone resolution only: ZoneInfo is built from a configured timezone or constant; no calendar day is computed here.")
        return None
    if site.kind == "date-extraction" and isinstance(node.func, ast.Attribute):
        receiver = node.func.value
        if isinstance(receiver, ast.Call) and isinstance(receiver.func, ast.Attribute) and receiver.func.attr == "astimezone" \
                and receiver.args:
            kind = _explicit_zone(receiver.args[0], owner)
            if kind == "zone":
                return ("explicit_zone_day", "Converts the instant with an explicit astimezone(zone) before the day is read.")
            if kind == "utc":
                return ("explicit_utc_day", "Reads the explicit UTC calendar day of an instant (astimezone(UTC)); an accounting day, not an implicit local day.")
        if isinstance(receiver, ast.Call) and ast.unparse(receiver.func).split(".")[-1] == "strptime":
            return ("parsed_calendar_string", "Reads the date of a naive datetime parsed from text (strptime): a calendar date a person typed, never an instant converted between zones.")
        if _converted(receiver, owner):
            return ("converted_local_call", "Reads the day straight off an explicit-zone conversion (localtime(x, zone) / to_local(space, x)).")
        if isinstance(receiver, ast.Name):
            values = _bindings(owner, receiver.id)
            if values and all(_converted(v, owner) for v in values):
                return ("converted_local_name", "Day is read from a value bound in this function by an explicit-zone conversion (astimezone/to_local/localtime(x, zone)).")
        name = receiver.slice.value if isinstance(receiver, ast.Subscript) and isinstance(receiver.slice, ast.Constant) \
            else receiver.attr if isinstance(receiver, ast.Attribute) else None
        if name in BUCKET_NAMES and _zoned_trunc(tree):
            return ("trunc_bucket_date", "Reads the date of a Trunc/period_expression bucket from this module; the date is the bucket's own calendar day (zone reviewed at the Trunc).")
        return None
    if site.kind == "calendar-bypass":
        explicit = (len(node.args) > 1 and _explicit_zone(node.args[1], owner) is not None) or any(
            k.arg in {"timezone", "tz"} and _explicit_zone(k.value, owner) is not None for k in node.keywords)
        if explicit:
            return ("explicit_zone_localtime", "Passes an explicit zone to localtime/localdate; this is not the implicit current-timezone read.")
        if _under_override(node, parents):
            return ("override_zone_localtime", "Implicit localtime(x) lexically inside timezone.override(<configured timezone>); the current zone is the space's for that block.")
    return None


def _under_override(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return False
        if isinstance(node, ast.With):
            for item in node.items:
                call = item.context_expr
                if (isinstance(call, ast.Call) and ast.unparse(call.func).split(".")[-1] == "override"
                        and ast.unparse(call.func).startswith(("timezone", "django.utils.timezone"))
                        and len(call.args) == 1 and _configured(call.args[0])):
                    return True
    return False
