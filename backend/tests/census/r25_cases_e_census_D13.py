"""Round 25 (lane e, `r25e`): the rows lane c left open (groupings, self-service, venue, supervised sessions, subject export, cards,
labels, low stock, and the event-reimbursement readers that need the ported `world` fixture).

Registered through `r14_cases_census_D13.lane_modules()` (a glob over `r25_cases_*_census_D13.py`): this lane writes ONLY its
own files and never the gap JSON. `SHADOW_PAIRS` are the (case, key) pairs proved by `shadow_cycle`: an earlier guard of the same
reader answers first while the key is off. Reviewed N/A rows are in `r25_na_e_census_D13.py`.
"""
from tests.census.r25_e_misc_census_D13 import CASES as MISC, SHADOW_PAIRS as MISC_SHADOW
from tests.census.r25_e_reimb_census_D13 import CASES as REIMBURSEMENTS, SHADOW_PAIRS as REIMBURSEMENT_SHADOW

CASES = {**MISC, **REIMBURSEMENTS}
SHADOW_PAIRS = MISC_SHADOW + REIMBURSEMENT_SHADOW
