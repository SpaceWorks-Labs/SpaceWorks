"""Round 21, lane A (`r25`): the reader cases of `apps/hardware_requests`, `apps/integrations` and `apps/makerspaces`.

Registered through `r14_cases_census_D13.lane_modules()` (a glob over `r25_cases_*_census_D13.py`): this lane writes ONLY
its own files and never the gap JSON. `SHADOW_PAIRS` are the (case, key) pairs proved by `shadow_cycle`: an earlier
unconditional guard of the same reader answers first while the key is off (see `shadow_census_D13`).
"""
from tests.census.r25_hr_census_D13 import CASES as HARDWARE
from tests.census.r25_hr_context_census_D13 import CASES as CONTEXT, SHADOW_PAIRS as CONTEXT_SHADOW
from tests.census.r25_integrations_census_D13 import CASES as INTEGRATIONS
from tests.census.r25_spaces_census_D13 import CASES as SPACES

CASES = {**HARDWARE, **CONTEXT, **INTEGRATIONS, **SPACES}
SHADOW_PAIRS = CONTEXT_SHADOW + (
    ('r25a_authorized_loans', 'feature:loans.enabled'),
    ('r25a_waitlist_leave', 'feature:loans.enabled'),
    ('r25a_checkout_tool', 'feature:inventory.self_checkout'),
)
