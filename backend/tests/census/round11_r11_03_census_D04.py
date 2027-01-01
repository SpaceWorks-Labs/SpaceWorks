"""Round 11 round-11 shard 03 (decision 832): guest passes and the wallet pass - ONE ``GuestPass`` family.

A pass lives in ``[valid_from, valid_until)`` (``round11_r5_world``: three probe clocks around the scenario day's local end):

* ``wallet.guest.scan``  valid while ``now < valid_until`` (strict) and once ``now >= valid_from`` (inclusive)
* ``wallet.guest.content``  the printed end is the space's LOCAL wall clock (``00:00`` of the next local day), never the UTC time
* ``notifications_guest_passes.send_expiring_notices`` and ``guest_pass_sweeps.run_guest_pass_sweeps``  the "ends within the hour" window
  is ``now < valid_until <= now + 1 h``
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
_ENDS = make("apps.makerspaces.models.GuestPass", "valid_until", kind="sponsored",
             holder=lambda tenant, value: new_user("gp"), valid_from=lambda tenant, value: value - DAY,
             pass_date=lambda tenant, value: (value - DAY).date())
_STARTS = make("apps.makerspaces.models.GuestPass", "valid_from", kind="sponsored",
               holder=lambda tenant, value: new_user("gp"), valid_until=lambda tenant, value: value + DAY,
               pass_date=lambda tenant, value: value.date())


def _scan(invoke, tenant, at, row):
    return [row.pk] if invoke(row, now=at)["valid"] else []


def _notified(invoke, tenant, at, row):
    return invoke(at, makerspace=tenant.space)


def _swept(invoke, tenant, at, row):
    return invoke(now=at)["notified"]


def content(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    row = _ENDS(own, case.bounds[1])
    from zoneinfo import ZoneInfo
    local = case.bounds[1].astimezone(ZoneInfo("America/New_York"))  # the next local midnight, with its zone
    assert invoke(row)["valid_until"] == f"{case.date + DAY:%d %b %Y} 00:00 {local:%Z}", case.name


_W = "card_designs.wallet.guest"
_N = "makerspaces.notifications_guest_passes"
_S = "makerspaces.guest_pass_sweeps"
_WINDOW = ((_ENDS, "live_gt", ZERO), (_ENDS, "due_lte", -HOUR))
CASES = {
    key(_W, "scan"): liveness(key(_W, "scan"), ((_ENDS, "live_gt", ZERO), (_STARTS, "due_lte", ZERO)), _scan, scoped=False),
    key(_W, "content"): callable_case(key(_W, "content"), content),
    key(_N, "send_expiring_notices"): liveness(key(_N, "send_expiring_notices"), _WINDOW, _notified, scoped=False,
                                               flag=True, per_probe=True),
    key(_S, "run_guest_pass_sweeps"): liveness(key(_S, "run_guest_pass_sweeps"), _WINDOW, _swept, scoped=False,
                                               flag=True, per_probe=True),
}
DATABASE_CASES = set(CASES)
