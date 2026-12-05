"""Every old proof-gap entry must remain incapable of granting an xfail."""
from types import SimpleNamespace

from tests.census.registry_census_D03 import DEFECTS, STAFF_PRINT, defect_for, known_gaps


def test_no_proof_gap_can_receive_an_expected_failure():
    # CENSUS-D03-1 (staff print_count) was fixed in round 3; the registry is empty, so nothing is expected to fail.
    records = known_gaps()
    marked = {key for key, (fingerprint, _, _) in records.items()
              if defect_for(SimpleNamespace(key=key, fingerprint=fingerprint)) is not None}
    assert marked == set()
    assert DEFECTS == {}


def test_a_fixed_defect_cannot_inherit_its_old_mark():
    assert defect_for(SimpleNamespace(key=STAFF_PRINT, fingerprint="0" * 64)) is None
    assert defect_for(SimpleNamespace(key=STAFF_PRINT,
                                      fingerprint="c48e8cbdc9123b3361d0079a1e4893501af028fd300b608dfd3cd041bf814009")) is None
