"""Reviewed corrections to citations that never reference their route (decision 1195, CITE-AUDIT).

``citation_fixes.json`` is a list of ``{"key": [route, METHOD], "cell": "states:<state>"|"roles"|"tenancy",
"drop": [node ids], "add": [node ids]}``. ``guard_core.load_registry`` applies it over the merged matrix files, so a
dropped citation no longer counts and a cell left with none is UNCOVERED (the gap report shows it). It is an overlay
rather than an edit of ``matrix_<module>.py`` because those files build entries from shared lists and are edited by
several lanes at once. A fix whose ``drop`` target is no longer cited anywhere is STALE: ``stale`` reports it and
``test_citation_relevance`` fails until the entry is deleted, so the file cannot rot into dead weight.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from .matrix_kit import UNCOVERED

FIXES_FILE = Path(__file__).parent / "citation_fixes.json"


def load_fixes() -> list:
    if not FIXES_FILE.is_file():
        return []
    return json.loads(FIXES_FILE.read_text(encoding="utf-8"))


def _cell(entry: dict, cell: str):
    if cell in ("roles", "tenancy"):
        return entry, cell
    return entry["states"], cell.split(":", 1)[1]


def _nodes(holder, name) -> list:
    value = holder.get(name, UNCOVERED)
    return [] if value == UNCOVERED else list(value)


def apply_fixes(registry: dict, fixes=None):
    """Return ``(fixed deep copy, problems)``; ``problems`` lists fixes that name an unknown route or a node no longer cited."""
    fixed = copy.deepcopy(registry)
    problems = []
    for fix in load_fixes() if fixes is None else fixes:
        key = tuple(fix["key"])
        if key not in fixed:
            problems.append((key, fix["cell"], "route is not registered"))
            continue
        holder, name = _cell(fixed[key], fix["cell"])
        current = _nodes(holder, name)
        for node in fix.get("drop", []):
            if node not in current:
                problems.append((key, fix["cell"], f"dropped node is no longer cited: {node}"))
        current = [n for n in current if n not in fix.get("drop", [])]
        current += [n for n in fix.get("add", []) if n not in current]
        holder[name] = current or UNCOVERED
    return fixed, problems
