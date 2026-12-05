"""D15 writer census engine (CENSUS-D15-3): every state-changing writer gets ONE disposition.

The writer set is the source discovery in ``test_notifications_census_D15_source.inventory()``; nothing here is a
per-writer list. A disposition is derived by FAMILY, in this order (first match wins):

1. explicit reviewed rows (``TRANSITIONS``: six loan writers with behavioural oracles) - class ``notify``;
2. decision overrides (``families_decisions_census_D15``) - class ``audit_only_decision`` with a decision number;
3. DIRECT notify: the writer's own forward call graph reaches a transport sink through a producer, and the
   functions on that path name at least one catalogue event key - class ``notify``;
4. DECLARED notify (``families_notify_census_D15``): signal / port / dynamic producers the graph cannot see, with the
   event keys and a cited behavioural test - class ``notify``;
5. INTERNAL families (``families_internal_census_D15``) - class ``internal`` with a one-line reason;
6. VIA-ENTRYPOINT notify: a caller within two edges has a direct notify path - class ``notify``;
7. AUDIT-ONLY module-rule families (``families_audit_only_census_D15``) - class ``audit_only_module``;
8. Named non-events pins (``pins_named_census_D15``) and the events remainder (``pins_events_census_D15``) - class ``pinned_events``, an exact frozen set.

Anything left over is ``unclassified`` and fails the guard. Graph reachability is classification evidence for WHICH
producers/events a writer reaches; the behavioural proof is a separate cited test per event key
(``event_proofs_census_D15.json``), validated with ``assert_cited`` so a deleted or weakened proof turns red.
"""
import ast
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from tests.census.test_notifications_census_D15_source import inventory, SINKS

HERE = Path(__file__).parent
CLASSES = ("notify", "audit_only_decision", "audit_only_module", "internal", "pinned_named", "pinned_events")


def _rows(glob, name):
    result = []
    for path in sorted(HERE.glob(glob)):
        for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                result.extend(ast.literal_eval(node.value))
    return result


def event_names():
    """Catalogue event keys; platform/operator keys also match their wire suffix (``account.x`` -> ``x``)."""
    names = set()
    for feature, event in _rows("test_notifications_census_D15_events_*.py", "EVENTS"):
        names.add(event)
        if feature in {"platform", "operator"}:
            names.add(event.partition(".")[2])
    return names


def event_pairs():
    return sorted(set(_rows("test_notifications_census_D15_events_*.py", "EVENTS")))


@lru_cache(maxsize=1)
def graph():
    data = inventory()
    by_identity = {entry[0]: name for name, entry in data["functions"].items()}
    forward, reverse = defaultdict(set), defaultdict(set)
    for caller, callee in data["edges"]:
        forward[caller].add(callee)
        reverse[callee].add(caller)
    sites = {by_identity[i] for i in data["sites"] if i in by_identity}
    return data, by_identity, forward, reverse, sites


@lru_cache(maxsize=1)
def reaches_producer():
    """Every function with a call path to a producer site (reverse closure), so walks stay on producer paths."""
    _, _, _, reverse, sites = graph()
    seen, pending = set(sites), list(sites)
    while pending:
        for caller in reverse.get(pending.pop(), ()):
            if caller not in seen:
                seen.add(caller)
                pending.append(caller)
    return seen


@lru_cache(maxsize=None)
def _own_strings(path):
    """{qualname: constants written inside that function} for one source file (module-level tables excluded)."""
    from tests.census.test_notifications_census_D15_source import BACKEND, owners
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))
    return {name: frozenset(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))
            for name, node in owners(tree)}


def own_strings(identity):
    path, _, qualname = identity.partition("::")
    return _own_strings(path).get(qualname, frozenset())


@lru_cache(maxsize=None)
def producer_path(start):
    """(producer site identities, event names on the path) for the forward walk that stops at producers."""
    data, _, forward, _, sites = graph()
    names, live = event_names(), reaches_producer()
    seen, pending, hit, strings = {start}, [start], set(), set()
    while pending:
        node = pending.pop()
        if node in data["functions"]:
            strings |= own_strings(data["functions"][node][0])
        if node in sites:
            hit.add(data["functions"][node][0])
            continue
        for callee in forward.get(node, ()):
            if callee not in seen and callee in live:
                seen.add(callee)
                pending.append(callee)
    return frozenset(hit), frozenset(strings & names)


def direct(ident):
    _, by_identity, *_ = graph()
    return producer_path(by_identity[ident]) if ident in by_identity else (frozenset(), frozenset())


def via_entrypoint(ident):
    """Callers within two edges that directly reach a producer: (caller identities, event names)."""
    data, by_identity, _, reverse, _ = graph()
    if ident not in by_identity:
        return frozenset(), frozenset()
    start = by_identity[ident]
    seen, level, callers, events = {start}, [start], set(), set()
    for _ in range(2):
        nxt = []
        for node in level:
            for caller in reverse.get(node, ()):
                if caller in seen or caller not in data["functions"]:
                    continue
                seen.add(caller)
                nxt.append(caller)
                sites, names = producer_path(caller)
                if sites and names:
                    callers.add(data["functions"][caller][0])
                    events |= names
        level = nxt
    return frozenset(callers), frozenset(events)


def rule_matches(rules, ident):
    return [rule for rule in rules if re.search(rule[1], ident)]


def classify(tables):
    """tables: dict with transitions, decisions, declared, internal, audit_only, events_pins."""
    data, *_ = graph()
    result = {}
    for ident in sorted(data["writers"]):
        result[ident] = _one(ident, tables)
    return result


def _one(ident, t):
    if ident in t["transitions"]:
        row = t["transitions"][ident]
        return ("notify", "reviewed-transition", {"events": (), "producer": ident, "citation": row[3]})
    hits = rule_matches(t["decisions"], ident)
    if hits:
        return ("audit_only_decision", hits[0][0], {"decision": hits[0][3], "reason": hits[0][2]})
    sites, names = direct(ident)
    if sites and names:
        return ("notify", "direct", {"events": tuple(sorted(names)), "producers": tuple(sorted(sites))})
    hits = rule_matches(t["declared"], ident)
    if hits:
        return ("notify", hits[0][0], {"events": hits[0][3], "citation": hits[0][4], "reason": hits[0][2]})
    hits = rule_matches(t["internal"], ident)
    if hits:
        return ("internal", hits[0][0], {"reason": hits[0][2]})
    callers, events = via_entrypoint(ident)
    if callers:
        return ("notify", "via-entrypoint", {"events": tuple(sorted(events)), "callers": tuple(sorted(callers))})
    hits = rule_matches(t["audit_only"], ident)
    if hits:
        return ("audit_only_module", hits[0][0], {"reason": hits[0][2], "rule": hits[0][3]})
    if ident in t["named_pins"]:
        return ("pinned_named", "named-pin", {"reason": t["named_pins"][ident]})
    if ident in t["events_pins"]:
        return ("pinned_events", "events-remainder", {})
    return ("unclassified", "-", {})


def proofs():
    return json.loads((HERE / "event_proofs_census_D15.json").read_text(encoding="utf-8"))
