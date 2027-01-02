"""Round 23 (lane C, `r25c`): the reader cases of accounts, bookings, boxes, card designs, machines, procurement, inventory,
warranty, devices, groupings, member answers, presence, separability and event reimbursements.

Registered through `r14_cases_census_D13.lane_modules()` (a glob over `r25_cases_*_census_D13.py`): this lane writes ONLY its
own files and never the gap JSON. `SHADOW_PAIRS` are the (case, key) pairs proved by `shadow_cycle`: an earlier unconditional
guard of the same reader answers first while the key is off (see `shadow_census_D13`).
"""
from tests.census.r25_c_accounts_census_D13 import CASES as ACCOUNTS
from tests.census.r25_c_machines_census_D13 import CASES as MACHINES
from tests.census.r25_c_spaces_census_D13 import CASES as SPACES, SHADOW_PAIRS as SPACES_SHADOW

CASES = {**ACCOUNTS, **MACHINES, **SPACES}
SHADOW_PAIRS = SPACES_SHADOW
