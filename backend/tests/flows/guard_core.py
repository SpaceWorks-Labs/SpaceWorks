"""Pure logic of the edit-flow coverage guard (decision 1123); no Django, so it is drift-testable.

``surfaces``   {key: {"module": app, "route": str|None}}   every state-changing endpoint/action/command
``registry``   {key: entry}                                the merged ``EDIT_FLOW_MATRIX`` of all modules
``excluded``   {key: reason}                               non-edit writes, each with a reason
"""
from __future__ import annotations

import importlib
import pkgutil
import re
from pathlib import Path

from .matrix_kit import UNCOVERED
from .node_ids import node_exists

MIN_REASON = 12


def load_registry(raw=False):
    """Merge every ``matrix_<module>*.py``; return (registry, {key: file module}, duplicate keys).

    The reviewed citation corrections of ``citation_fixes.json`` are applied unless ``raw`` (decision 1195)."""
    importlib.invalidate_caches()
    registry, owner, dupes, owner_file = {}, {}, [], {}
    for mod in sorted(m.name for m in pkgutil.iter_modules([str(Path(__file__).parent)])):
        if not mod.startswith("matrix_") or mod == "matrix_kit":
            continue
        module = importlib.import_module(f"tests.flows.{mod}")
        for key, entry in module.EDIT_FLOW_MATRIX.items():
            if key in registry:
                dupes.append((key, owner_file[key], mod))
            owner_file[key] = mod
            registry[key] = entry
            owner[key] = re.sub(r"_\d+$", "", mod[len("matrix_"):])
    if not raw:
        from .cite_fixes import apply_fixes

        registry, _problems = apply_fixes(registry)
    return registry, owner, dupes


def excluded_covers(key, info, excluded, excluded_prefixes):
    from .excluded import EXCLUDED_NAME_PATTERNS

    if key in excluded:
        return True
    name = info.get("name") or ""
    if any(re.match(pattern, name) for pattern, _why in EXCLUDED_NAME_PATTERNS):
        return True
    route = info.get("route") or ""
    return any(route.startswith(p) for p in excluded_prefixes)


def unregistered(surfaces, registry, excluded, excluded_prefixes):
    return sorted(
        k for k, i in surfaces.items()
        if k not in registry and not excluded_covers(k, i, excluded, excluded_prefixes)
    )


def stale(surfaces, registry):
    return sorted(k for k in registry if k not in surfaces)


def _nodes(value):
    return [] if value == UNCOVERED else list(value)


def malformed(registry, states_of, known_objects):
    """Structural problems per entry: unknown object/state, empty evidence, missing reason."""
    problems = []
    for key, e in registry.items():
        obj = e.get("object")
        if obj not in known_objects:
            problems.append((key, f"unknown object {obj!r}"))
            continue
        states = set(states_of(obj))
        for s, nodes in e["states"].items():
            if s not in states:
                problems.append((key, f"state {s!r} not declared for {obj}"))
            elif nodes != UNCOVERED and not nodes:
                problems.append((key, f"state {s!r} has an empty node list (use UNCOVERED or na)"))
        for s, reason in e["na"].items():
            if s not in states and s not in ("roles", "tenancy"):
                problems.append((key, f"na state {s!r} not declared for {obj}"))
            if len(str(reason).strip()) < MIN_REASON:
                problems.append((key, f"na {s!r} needs a reviewed reason"))
            if s in e["states"] and e["states"][s] != UNCOVERED:
                problems.append((key, f"state {s!r} is both covered and na"))
    return problems


def missing_nodes(registry):
    bad = []
    for key, e in registry.items():
        cited = [n for v in e["states"].values() for n in _nodes(v)]
        cited += _nodes(e["roles"]) + _nodes(e["tenancy"]) + list(e.get("seen", []))
        bad += [(key, n) for n in cited if not node_exists(n)]
    return bad


def gaps(registry, owner, states_of):
    """Per module: {"routes": uncovered entry count, "states": n, "roles": n, "tenancy": n, "total": n}."""
    out = {}
    for key, e in registry.items():
        module = owner.get(key, "?")
        row = out.setdefault(module, {"routes": 0, "states": 0, "roles": 0, "tenancy": 0, "total": 0})
        row["total"] += 1
        open_states = [
            s for s in states_of(e["object"])
            if s not in e["na"] and e["states"].get(s, UNCOVERED) == UNCOVERED
        ]
        r = e["roles"] == UNCOVERED and "roles" not in e["na"]
        t = e["tenancy"] == UNCOVERED and "tenancy" not in e["na"]
        row["states"] += len(open_states)
        row["roles"] += int(r)
        row["tenancy"] += int(t)
        row["routes"] += int(bool(open_states) or r or t)
    return out


def format_gaps(table):
    lines = [f"{'module':<22}{'entries':>8}{'open':>6}{'states':>8}{'roles':>7}{'tenancy':>9}"]
    totals = dict.fromkeys(("total", "routes", "states", "roles", "tenancy"), 0)
    for module in sorted(table):
        r = table[module]
        lines.append(f"{module:<22}{r['total']:>8}{r['routes']:>6}{r['states']:>8}{r['roles']:>7}{r['tenancy']:>9}")
        for k in totals:
            totals[k] += r[k]
    lines.append(f"{'ALL':<22}{totals['total']:>8}{totals['routes']:>6}{totals['states']:>8}{totals['roles']:>7}{totals['tenancy']:>9}")
    return "\n".join(lines)
