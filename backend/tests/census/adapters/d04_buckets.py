"""Source-only review of ``<bucket>.date()`` reads whose bucket is built in ANOTHER module (round 8).

``d04_calendar.trunc_bucket_date`` only credits a bucket read when the Trunc/period_expression sits in
the same module. Report builders usually get their buckets from a shared helper (``dated``, ``buckets``,
``*_facts``). A read is credited here only when ALL of these hold in the CURRENT source:

* the site is ``<expr>.date()`` and the receiver names a bucket (``period`` / ``report_period`` / ``day``);
* the enclosing function calls a function it imports (or defines) that itself calls
  ``period_expression(..., makerspace=<name>)`` or ``Trunc*(..., tzinfo=<explicit zone>)``;
  the bucket is therefore truncated in that space's own zone, and ``.date()`` of an aware datetime
  in its own zone is that zone's calendar day.

A caller that stops using such a producer, or a producer that loses the explicit zone, falls back to an
unreviewed gap.
"""
import ast
import re

from tests.census.adapters import d04_calendar as calendar, d04_delegation as delegation

BUCKET = re.compile(r"(?:period|report_period|day|bucket)", re.I)
TRUNC = {"TruncDay", "TruncWeek", "TruncMonth", "period_expression", "trunc"}


def _zoned_call(node):
    if not isinstance(node, ast.Call):
        return False
    name = ast.unparse(node.func).split(".")[-1]
    if name == "period_expression":
        return any(k.arg == "makerspace" and not (isinstance(k.value, ast.Constant) and k.value.value is None)
                   for k in node.keywords)
    return name in TRUNC and any(k.arg == "tzinfo" and not (isinstance(k.value, ast.Constant) and k.value.value is None)
                                 for k in node.keywords)


def _produces_zoned_bucket(function):
    return any(_zoned_call(n) for n in ast.walk(function))


def _producer(owner, path):
    """Name of an imported/local function called by ``owner`` that builds a zoned bucket, else None."""
    tree = delegation.tree_of(path)
    imported, local = {}, {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            target = delegation.module_path(delegation.absolute(node, path))
            for alias in node.names:
                if target:
                    imported[alias.asname or alias.name] = (target, alias.name)
    for call in ast.walk(owner):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)):
            continue
        name = call.func.id
        if name in local and local[name] is not owner and _produces_zoned_bucket(local[name]):
            return path + "::" + name
        if name in imported:
            target, original = imported[name]
            function = delegation.top_level_function(delegation.tree_of(target), original)
            if function is not None and _produces_zoned_bucket(function):
                return target + "::" + original
    return None


def derive_remote_bucket(site):
    """(class, reason) when the site's bucket comes from a zoned producer, else None."""
    if site.kind != "date-extraction":
        return None
    node, owner, _ = calendar._call(site)
    if node is None or not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    if not (isinstance(node.func, ast.Attribute) and node.func.attr == "date" and not node.args):
        return None
    receiver = ast.unparse(node.func.value)
    if not BUCKET.search(receiver) or "astimezone" in receiver:
        return None
    producer = _producer(owner, site.path)
    if producer is None:
        return None
    return ("remote_zoned_bucket",
            f"Reads the date of a bucket built by {producer}, which truncates in the space's own zone "
            "(explicit makerspace/tzinfo); an aware datetime's date in its own zone is that calendar day.")
