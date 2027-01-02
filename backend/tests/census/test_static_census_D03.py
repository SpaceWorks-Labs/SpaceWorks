"""Every discovered mutation receives a local proof or a strict, pinned failure.

The outstanding review entries are NOT proof of universal concurrency safety.
In particular an append-only INSERT or a caller-owned lock must be reviewed
interprocedurally; lack of a local certificate does not establish a race.
"""
import re

import pytest

from tests.areas import owners_for_app
from tests.census.proof_census_D03 import certificate
from tests.census.registry_census_D03 import DEFECTS, EXEMPTIONS, defect_for, known_gaps, source_location
from tests.census.source_census_D03 import census

TREES, DECLARATIONS, SITES = census()
GAPS = known_gaps()


def parameters():
    for site in SITES:
        marks = [getattr(pytest.mark, f"area_{area}") for area in owners_for_app(site.path.split("/")[1])]
        defect = defect_for(site)
        # New sites and changed code cannot inherit an expected failure by name.
        if defect is not None:
            marks.append(pytest.mark.xfail(strict=True, raises=AssertionError,
                                          reason=defect.reason))
        yield pytest.param(site, id=site.key, marks=marks)


@pytest.mark.parametrize("site", parameters())
def test_mutation_has_concurrency_certificate(site):
    if site.key in EXEMPTIONS:
        fingerprint, reason = EXEMPTIONS[site.key]
        assert fingerprint == site.fingerprint, source_location(site)
        assert isinstance(reason, str) and len(reason.strip()) >= 20 and "\n" not in reason
        return
    assert certificate(site) is not None, source_location(site)


def test_review_ledger_has_no_drift_or_unreasoned_exemptions():
    current = {site.key: site for site in SITES}
    assert len(current) == len(SITES)
    assert set(GAPS) <= current.keys(), "Remove retired review records after reviewing the source change."
    assert set(DEFECTS) <= current.keys()
    assert set(EXEMPTIONS) <= current.keys()
    assert not (set(EXEMPTIONS) & set(GAPS)), "An unresolved proof cannot also be exempted."
    changed = sorted(key for key, (fingerprint, _, _) in GAPS.items()
                     if fingerprint != current[key].fingerprint)
    assert not changed, f"Re-review {len(changed)} changed D03 operations:\n" + "\n".join(changed)
    for key, (fingerprint, identifier, reason) in GAPS.items():
        assert re.fullmatch(r"[0-9a-f]{64}", fingerprint), key
        assert re.fullmatch(r"CENSUS-D03-\d+", identifier), key
        assert len(reason.strip()) >= 20 and "\n" not in reason, key
    for key, defect in DEFECTS.items():
        assert re.fullmatch(r"CENSUS-D03-\d+", defect.identifier), key
        assert defect.fingerprint == current[key].fingerprint, key
        assert re.fullmatch(r"backend/.+\.py:\d+", defect.location), key
        assert defect.location.rsplit(":", 1)[0] == "backend/" + current[key].path, key
        assert len(defect.problem.strip()) >= 20 and len(defect.fix.strip()) >= 20, key
    for key, (fingerprint, reason) in EXEMPTIONS.items():
        assert fingerprint == current[key].fingerprint, key
        assert isinstance(reason, str) and len(reason.strip()) >= 20 and "\n" not in reason, key


def test_source_roots_and_state_numeric_field_discovery_are_live():
    assert {path.split("/")[0] for path in TREES} == {"apps", "config"}
    assert {"available_quantity", "capacity", "print_count", "version", "amount", "size_bytes"} <= {
        name for _, _, name, _ in DECLARATIONS}
    assert {"save", "save_stock_change", "update", "bulk_update", "create", "bulk_create",
            "get_or_create", "update_or_create", "execute", "executemany"} <= {site.kind for site in SITES}
