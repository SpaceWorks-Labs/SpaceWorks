"""Exact pinned ratchets for the UNFINISHED D07 inventories (decision 1254(b), as D09/D10/D11 in 1249/1252).

A D07 inventory guard that lists the slots, operations or fields still lacking an executable HTTP case used to demand
an empty list, so one unfinished census turned the baseline red. Each such list is now pinned in
``open_inventory_census_D07.json`` under its guard name: a NEW gap fails, and so does a pinned gap that has since been
closed. Nothing is exempted silently and no assertion is relaxed for what is already bound.
"""
import json
from pathlib import Path

PIN_FILE = Path(__file__).with_name("open_inventory_census_D07.json")


def _norm(rows):
    return sorted({json.dumps(row, sort_keys=True, default=list) for row in rows})


def assert_ratchet(name, current, pin_file=PIN_FILE):
    """Fail on a new gap or a closed one; the failure prints the exact re-pin payload for ``name``."""
    pinned = set(json.loads(pin_file.read_text(encoding="utf-8")).get("pins", {}).get(name, []))
    now = _norm(current)
    new, closed = sorted(set(now) - pinned), sorted(pinned - set(now))
    if new or closed:
        print("D07_OPEN_JSON", name, json.dumps(now))  # the exact re-pin payload
    assert not new and not closed, {"guard": name, "unclassified_new_gaps": new, "pinned_but_now_bound_or_gone": closed,
                                    "open_count": len(now)}
