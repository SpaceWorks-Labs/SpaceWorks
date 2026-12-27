"""An exemption names a live route; a stale or misspelt one would excuse nothing and hide that it does not."""

from tests.write_admission_census.catalog import api_mutations
from tests.write_admission_census.exclusions import EXCLUSIONS
from tests.write_admission_census.exempt import NO_WRITE, RETIRED_ROUTES


def test_exempt_routes_are_mounted_and_not_excluded_as_well():
    names = {(facts["name"] or "").rpartition(":")[2] for facts in api_mutations().values()}
    missing = sorted(set(NO_WRITE) - names)
    assert not missing, missing
    assert not set(RETIRED_ROUTES) - names
    assert not {name for name, _method in EXCLUSIONS} & set(NO_WRITE)
