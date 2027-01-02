"""Lane FIX-RENTAL-DST (decision 1042): ``build_loans.local_days`` counts started days by LOCAL wall-clock duration, on the five scenarios (New York).

* a local day (23 / 24 / 25 elapsed hours on a DST day) is exactly 1 day, one microsecond less is 1, one microsecond more is 2, an empty span is 0
"""
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key


def local_days(invoke, case, patch):
    space = NS(timezone="America/New_York")
    start, end = case.bounds
    assert invoke(space, start, start) == 0, case.name
    assert invoke(space, start, end - EDGE) == 1, case.name
    assert invoke(space, start, end) == 1, case.name
    assert invoke(space, start, end + EDGE) == 2, case.name


_L = "payments.pricing.build_loans"
CASES = {key(_L, "local_days"): callable_case(key(_L, "local_days"), local_days)}
