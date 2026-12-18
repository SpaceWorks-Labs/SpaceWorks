"""Round 22, lane B (`r25b`): the reader cases of `apps/payments`, `apps/admin_api`, `apps/events` and `apps/operations`.

Registered through `r14_cases_census_D13.lane_modules()` (a glob over `r25_cases_*_census_D13.py`): this lane writes ONLY
its own files and never the gap JSON. `SHADOW_PAIRS` are the (case, key) pairs proved by `shadow_cycle`.
"""
from tests.census.r25_b_admin_census_D13 import CASES as ADMIN
from tests.census.r25_b_events_census_D13 import CASES as EVENTS, SHADOW_PAIRS as EVENTS_SHADOW
from tests.census.r25_b_operations_census_D13 import CASES as OPERATIONS
from tests.census.r25_b_payments_census_D13 import CASES as PAYMENTS

CASES = {**ADMIN, **EVENTS, **OPERATIONS, **PAYMENTS}
SHADOW_PAIRS = EVENTS_SHADOW
