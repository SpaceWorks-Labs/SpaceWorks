"""D03 review ledger. Unknown proofs are visible failures, never exemptions.

Historical gap shards pin the enclosing AST, not a permissive path/name pattern.
They never authorize xfails; only DEFECTS below are confirmed product defects.
"""
from importlib import import_module
from pathlib import Path
from dataclasses import dataclass

from tests.census.source_census_D03 import BACKEND

# Format for an actual exemption: exact site key -> (AST fingerprint, reason).
# There are deliberately no category-wide/path-wide exemptions.
# Decision 827: individually reviewed sites live in `exemptions_<lane>_NN_census_D03.py` shards exporting EXEMPTIONS
# (exact key -> (fingerprint, site-specific reason)); a key claimed by two shards fails collection.
EXEMPTIONS = {}
for _path in sorted(Path(__file__).parent.glob("exemptions_*_census_D03.py")):
    _rows = import_module("tests.census." + _path.stem).EXEMPTIONS
    assert not EXEMPTIONS.keys() & _rows.keys(), f"{_path.name}: {sorted(EXEMPTIONS.keys() & _rows.keys())}"
    EXEMPTIONS.update(_rows)


@dataclass(frozen=True)
class Defect:
    identifier: str
    fingerprint: str
    location: str
    problem: str
    fix: str

    @property
    def reason(self):
        return f"{self.identifier}: {self.location}: {self.problem} Fix: {self.fix}"


STAFF_PRINT = "apps/card_designs/staff_card_services.py::record_print::save#1"
# CENSUS-D03-1 (staff print_count lost update) was fixed in product code in round 3: record_print now reloads the
# card under select_for_update inside transaction.atomic. The registry is empty on purpose; a new confirmed defect
# is added here with its fingerprint and fix, and only then may a strict xfail be granted.
DEFECTS = {}


def defect_for(site):
    """Proof debt never grants an xfail, even when its fingerprint matches."""
    defect = DEFECTS.get(site.key)
    return defect if defect is not None and defect.fingerprint == site.fingerprint else None


def known_gaps():
    result = {}
    for path in sorted(Path(__file__).parent.glob("gaps_*_census_D03.py")):
        module = import_module(f"tests.census.{path.stem}")
        overlap = result.keys() & module.GAPS.keys()
        if overlap:
            raise AssertionError(f"Duplicate D03 gap keys: {sorted(overlap)}")
        result.update(module.GAPS)
    return result


def source_location(site):
    return f"{BACKEND / site.path}:{site.line} ({site.receiver}, {site.fields})"
