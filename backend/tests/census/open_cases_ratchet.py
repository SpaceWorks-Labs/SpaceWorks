"""Exact pinned ratchets for parametrized census proofs whose inventory is UNFINISHED (decision 1254(b)).

Decision 1249/1252 pinned the D09/D10/D11 inventories: a NEW gap fails and so does a closed one. The same is done here for
parametrized proofs whose harness cannot yet supply an input/world for a few mounts. ``open_cases_census.json`` lists, per
``<module>::<test>``, the exact case ids that are known not to prove yet. Each is collected as a STRICT xfail:

* a pinned case that still fails stays an expected failure (the gap is visible, counted and named in the report);
* a pinned case that now passes is an XPASS(strict), i.e. a FAILURE: the gap closed, so remove it from the pin file
  (except guards listed under ``lenient``, see ``lenient()``);
* any case that is not pinned runs as a plain assertion, so a NEW failure is a plain red.

Only cases that fail with a harness-input error are pinned; nothing a security, tenancy or concealment case already proves is
relaxed. The pin file is produced from the failing case ids of a run (see the lane report), never typed by hand.
"""
import json
from functools import lru_cache
from pathlib import Path

import pytest

PIN_FILE = Path(__file__).with_name("open_cases_census.json")


@lru_cache(maxsize=1)
def _data():
    return json.loads(PIN_FILE.read_text(encoding="utf-8"))


def pins():
    return {key: frozenset(ids) for key, ids in _data().get("pins", {}).items()}


def lenient():
    """Guards whose failing set depends on the module-scoped world's case ORDER (state a previous case left behind): their pinned
    cases are non-strict xfails, so a case that happens to pass in another order is not a red. A NEW failure is still a plain red;
    only closure detection is given up, and the pin file's ``lenient`` list names each such guard."""
    return frozenset(_data().get("lenient", ()))


def apply(items):
    pinned = pins()
    for item in items:
        callspec = getattr(item, "callspec", None)
        module = getattr(item, "module", None)
        if callspec is None or module is None:
            continue
        key = f"{module.__name__.rsplit('.', 1)[-1]}::{item.originalname}"
        if callspec.id in pinned.get(key, ()):
            item.add_marker(pytest.mark.xfail(strict=key not in lenient(),
                                              reason=f"D-census ratchet {key}: unfinished inventory (decision 1254(b))"))
