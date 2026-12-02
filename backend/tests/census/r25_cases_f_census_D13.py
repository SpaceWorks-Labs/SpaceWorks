"""Round 26, lane f (`r25f`): the eleven blockers lane b (round 22) left open.

Registered through `r14_cases_census_D13.lane_modules()` (a glob over `r25_cases_*_census_D13.py`): this lane writes ONLY its
own files and never the gap JSON. `SHADOW_PAIRS` are the (case, key) pairs proved by `shadow_cycle`. Rows closed by a
reviewed N/A instead of a case live in `r25_na_f_census_D13.py`.
"""
from tests.census.r25_f_admin_census_D13 import CASES as ADMIN, SHADOW_PAIRS as ADMIN_SHADOW
from tests.census.r25_f_events_census_D13 import CASES as EVENTS, SHADOW_PAIRS as EVENTS_SHADOW

CASES = {**ADMIN, **EVENTS}
SHADOW_PAIRS = ADMIN_SHADOW + EVENTS_SHADOW
