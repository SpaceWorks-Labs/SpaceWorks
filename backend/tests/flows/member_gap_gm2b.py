"""GAP-MEMBER2B promotion of the commands, control actions and OAuth protocol routes (decisions 1169, 1172).

Merge-only like ``member_gap_gmem``: a cell is filled only while it is still UNCOVERED, so reviewed evidence is never
overwritten and no key is duplicated. Called from the end of ``member_gap_gmem.apply``.
"""
from __future__ import annotations

from .matrix_kit import UNCOVERED
from .member_gap_gm2b_data import EVIDENCE


def _fill(entry, ev):
    states, na = dict(entry["states"]), dict(entry["na"])
    for state, nodes in ev.get("states", {}).items():
        if states.get(state, UNCOVERED) == UNCOVERED and state not in na:
            states[state] = list(nodes)
    for state, reason in ev.get("na", {}).items():
        if states.get(state, UNCOVERED) == UNCOVERED:
            na[state] = reason
    roles, tenancy = entry["roles"], entry["tenancy"]
    if roles == UNCOVERED and "roles" not in na and ev.get("roles"):
        roles = list(ev["roles"])
    if tenancy == UNCOVERED and "tenancy" not in na and ev.get("tenancy"):
        tenancy = list(ev["tenancy"])
    return {**entry, "states": states, "na": na, "roles": roles, "tenancy": tenancy}


def apply(matrix):
    for key, ev in EVIDENCE.items():
        if key in matrix:
            matrix[key] = _fill(matrix[key], ev)
