"""Round 11 round-9 shard 01 (decision 832): stored-instant liveness rows built from the r5/r8 ``liveness`` contract.

The stored instant sits at the scenario day's END in New York; the clock probes ``end - 1us``, ``end``, ``end + 1us``.

* ``membership_renewals.current_terms``  a term covers from ``starts_at <= now`` (``due_lte``) until its grace ends
  (``grace_end > now``, ``live_gt``), exactly the rule ``holders_member.live_terms`` proves for the card holders.
* ``services_adapter_safety._already_off``  an "off" power command suppresses another while
  ``created_at >= now - 600 s`` (``live_gte`` with the cooldown as the lag).
"""
from datetime import timedelta

from tests.census.round11_r8_08_census_D04 import _term_grace, _term_starts
from tests.census.round11_r8_world_census_D04 import ZERO, liveness, make
from tests.census.scenarios_census_D04 import key

COOLDOWN = timedelta(seconds=600)


def _current_terms(invoke, tenant, at, row):
    return invoke(row.membership_row, now=at)


def _off_command(tenant, value):
    return make("apps.devices.models.AdapterCommand", "created_at", capability="control", command="power",
                params={"on": False})(tenant, value)


def _already_off(invoke, tenant, at, row):
    return invoke(row.binding, at)


_TABLE = (
    ("makerspaces.membership_renewals", "current_terms",
     ((_term_grace, "live_gt", ZERO), (_term_starts, "due_lte", ZERO)), _current_terms, {"scoped": False}),
    ("devices.services_adapter_safety", "_already_off",
     ((_off_command, "live_gte", COOLDOWN),), _already_off, {"scoped": False, "flag": True}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)
