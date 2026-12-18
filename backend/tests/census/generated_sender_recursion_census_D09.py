"""Finiteness proof for the sender-key cycle: configuration_sender_key -> resolve_sender -> canonical_sender -> back.

Re-derived from the CURRENT source on every collection. The cycle can only close through
`resolve_sender(<makerspace>, ...)`; every call that configuration_sender_key (and sms_sender, which
canonical_sender reaches) makes to it passes the literal None, and resolve_sender reaches
canonical_sender only under `if makerspace is not None`. So a nested invocation never re-enters the
cycle: the second pass ends in resolve_sender's own makerspace-less branch.
"""
import ast
import inspect
import textwrap

from tests.census.generated_recursion_census_D09 import need, walk


def parse(function):
    source = inspect.getsource(inspect.unwrap(function))
    return next(node for node in ast.parse(textwrap.dedent(source)).body if isinstance(node, ast.FunctionDef))


def calls_named(fn, name):
    return [(node, parents) for node, parents in walk(fn)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name]


def prove_sender_key(function, fn):
    from apps.integrations import notification_sender as module
    from apps.integrations.messaging import resolver
    fn = parse(module.configuration_sender_key)  # the cycle is proved as a whole, whichever member the walk re-hits
    need([item.arg for item in fn.args.args] == ["config"], f"{fn.name}: signature drift")
    cycle = {"configuration_sender_key", "canonical_sender"}
    for owner in (fn, parse(module.sms_sender), parse(module.effective_credentials)):
        for node, _parents in walk(owner):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                need(node.func.id not in cycle, f"{owner.name}: calls {node.func.id} directly; cycle changed")
    for owner in (fn, parse(module.sms_sender)):
        for call, _parents in calls_named(owner, "resolve_sender"):
            first = call.args[0] if call.args else None
            need(isinstance(first, ast.Constant) and first.value is None,
                 f"{owner.name}: resolve_sender must be called with the literal None")
    entry = parse(resolver.resolve_sender)
    sites = calls_named(entry, "canonical_sender")
    need(len(sites) == 1, f"resolve_sender: expected one canonical_sender call, found {len(sites)}")
    call, parents = sites[0]
    guard = next((item for item in reversed(parents) if isinstance(item, ast.If)), None)
    need(guard is not None and ast.unparse(guard.test) == "makerspace is not None"
         and any(call in walk_set(stmt) for stmt in guard.body), "resolve_sender: canonical_sender guard drift")
    need(not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id in {"configuration_sender_key", "sms_sender"} for node, _p in walk(entry)),
         "resolve_sender: re-enters the sender key helpers")


def walk_set(node):
    return {item for item, _parents in walk(node)}
