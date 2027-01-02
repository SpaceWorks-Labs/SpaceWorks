"""The frozen fallback look (plan CARD-STUDIO-CANVA decision 9, ledger 961).

When a space has never published a design, resolution falls back to a shipped document. The built-in looks lost their
full-width edge bands in the Canva change, but a card already issued from that fallback must not change appearance, so the
fallback keeps returning the documents the builders produced BEFORE that change: `fixtures/legacy_defaults.json`, written
once by `scripts/export_canva_fixtures/l2_elements.py` and never regenerated. New designs, the template gallery and
`build()` use the new looks. To retire the fallback and let never-published spaces take the new looks, delete this module
and have `default_document` call `build`.
"""
import json
from copy import deepcopy
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "legacy_defaults.json"
_CACHE = {}


def legacy_document(domain):
    """A fresh copy of the frozen fallback document of a card domain."""
    if not _CACHE:
        _CACHE.update(json.loads(_PATH.read_text(encoding="utf-8"))["documents"])
    return deepcopy(_CACHE[domain])
