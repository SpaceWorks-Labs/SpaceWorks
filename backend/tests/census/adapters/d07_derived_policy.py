"""Source-derived role contracts (round 5): the committed JSON written by `d07_derive` (stdlib AST, no runtime).

Kept apart from the hand-reviewed REVIEWED_POLICY on purpose: a hand-reviewed row always wins, a derived row never
needs its class to be mounted (an unmounted class is simply never asked), and the drift guard
`test_role_contracts_derived_census_D07.py` re-derives the whole table from source and compares it to the JSON.
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "derived_role_contracts_census_D07.json"


def _load():
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    return {(cls, verb): tuple((kind, tuple(actions)) for kind, actions in clauses)
            for cls, verbs in raw.items() for verb, clauses in verbs.items()}


DERIVED_POLICY = _load()
