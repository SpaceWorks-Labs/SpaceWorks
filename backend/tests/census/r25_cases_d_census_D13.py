"""Round 24, lane D (`r25d`): the readers round 21 left blocked (contextual equipment, Telegram proofs, notification readers).

Registered through `r14_cases_census_D13.lane_modules()` (a glob over `r25_cases_*_census_D13.py`): this lane writes ONLY its
own files and never the gap JSON. `SHADOW_PAIRS` are the (case, key) pairs proved by `shadow_cycle`: an earlier guard of the
same reader answers first while the key is off (see `shadow_census_D13`).

* `r25d_pending_loans`: `_create_pending` reads `loans.enabled` behind `require_module_locked(maker, "request_workflow")`, which
  follows `loans.enabled`.
* `r25d_broadcast`: `notifications_p2_broadcasts.eligible` line 67 follows `feature_enabled(.., "membership.broadcasts")` in the
  same `and` chain, and that feature requires the `notifications` module, so it is pruned first.
"""
from tests.census.r25_d_notify_census_D13 import CASES as NOTIFY
from tests.census.r25_d_pending_census_D13 import CASES as PENDING
from tests.census.r25_d_telegram_census_D13 import CASES as TELEGRAM

CASES = {**PENDING, **TELEGRAM, **NOTIFY}
SHADOW_PAIRS = (
    ('r25d_pending_loans', 'feature:loans.enabled'),
    ('r25d_broadcast', 'notifications'),
)
