"""Merge helper for the GAP-MEMBER3 evidence modules (decision 1150). Not named ``matrix_*``: the guard does not load it.

``merge(matrix, spec)`` ADDS reviewed evidence to the entry of every key of ``spec`` that lives in ``matrix`` and keeps
what the entry already cites, so an earlier lane's evidence is never dropped. ``spec[key]`` is a dict with optional
``states`` ({state: [node ids]}), ``roles`` / ``tenancy`` ([node ids]), ``na`` ({cell: reason}) and ``seen``.
"""
from __future__ import annotations

import json
from pathlib import Path

from .matrix_kit import UNCOVERED

_SW = "tests/flows/test_role_sweep_gmem.py::"
ANON = _SW + "test_anonymous_gets_the_exact_challenge_on_every_authenticated_route"
MEMBER = _SW + "test_a_plain_member_is_refused_before_the_body_is_read_on_every_staff_route"
FOREIGN = _SW + "test_a_foreign_space_id_answers_exactly_like_an_unknown_one"


def _pins() -> dict:
    try:
        return json.loads((Path(__file__).parent / "gmem_role_pins.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def member_refusal(key) -> list[str]:
    """The sweep's plain-member probe, cited only where its pin is a 403 (a 404 on a fake id proves no role rule)."""
    pin = _pins().get(f"{key[0]}|{key[1]}")
    return [MEMBER] if pin and pin[0] == 403 else []


def _union(current, add):
    base = [] if current in (None, UNCOVERED) else list(current)
    return list(dict.fromkeys(base + list(add)))


def merge(matrix, spec):
    for key, add in spec.items():
        entry = matrix.get(key)
        if entry is None:
            continue
        for state, nodes in add.get("states", {}).items():
            entry["states"][state] = _union(entry["states"].get(state), nodes)
            entry["na"].pop(state, None)
        for cell in ("roles", "tenancy"):
            if add.get(cell):
                entry[cell] = _union(entry[cell], add[cell])
                entry["na"].pop(cell, None)
        for cell, reason in add.get("na", {}).items():
            covered = entry["states"].get(cell, UNCOVERED) != UNCOVERED if cell not in ("roles", "tenancy") else entry[cell] != UNCOVERED
            if not covered:
                entry["na"][cell] = reason
        if add.get("seen"):
            entry["seen"] = _union(entry.get("seen"), add["seen"])
