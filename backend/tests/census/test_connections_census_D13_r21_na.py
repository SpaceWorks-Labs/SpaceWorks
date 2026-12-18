"""Round 17: the premise behind the reviewed N/A of `r21_na_census_D13` still holds in the product source."""
from tests.census.r21_na_census_D13 import NA_KEYS, premise_holds, na_proofs


def test_unreachable_channel_modules_stay_unreachable_from_a_valid_destination_payload():
    assert premise_holds(), 'a destination payload can now select an addressed or in-app channel: prove those keys instead'
    assert set(key for _, _, key in na_proofs()) == set(NA_KEYS)


def test_retired_certification_surface_stays_unreachable():
    from tests.census.r21_retired_census_D13 import SITES, retired_premise, retired_proofs
    assert retired_premise(), 'the retired certification surface can run a handler again: prove those readers instead'
    assert set(retired_proofs()) == set(SITES)


def test_lane_na_premises_still_hold():
    """Every `r25_na_<lane>` file: its premise holds in the product source and its rows carry an `NA:` reason."""
    from tests.census.r21_na_census_D13 import lane_na_modules, lane_na_proofs
    for module in lane_na_modules():
        assert module.premise_holds(), (module.__name__, 'the N/A premise is false: prove those readers instead')
    assert all(reason.startswith('NA:') for reason in lane_na_proofs().values())
