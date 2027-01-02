"""Round 32 lane D shard 18 (decisions 627, 760, 1016): guest-pass end incidents (persisted world of ``tests/hardware_requests/test_guest_lending_223.py``), real function body.

``guest_liability.record_outstanding_at_pass_end(now)`` looks at sponsored passes with ``valid_until <= now`` AND ``valid_until >= now - 14 days`` (both inclusive, ELAPSED days): a pass still running one
microsecond before its end is not touched, one ending exactly now is, one that ended exactly 14 days ago still is, one microsecond older is out of the sweep. Each probe is a fresh pass and loan (a pass and a loan
are recorded once).
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.scenarios_census_D04 import EDGE, key

FORTNIGHT = timedelta(days=14)


def _recorded(space_world, valid_until, now):
    """One fresh guest, pass and loan in the shared space; passes of different probes end 100 days apart so their 14-day windows never meet."""
    from apps.hardware_requests import guest_liability
    from apps.hardware_requests.models import HardwareRequest
    from apps.makerspaces import guest_pass_issue
    from apps.makerspaces.models import GuestPass
    from tests.hardware_requests import test_guest_lending_223 as world
    makerspace = space_world
    sponsor = world._sponsor(makerspace, "r32d-sponsor-" + uuid4().hex[:8])  # one guest limit per sponsor (decision 2292b)
    guest = world.user("r32d-guest-" + uuid4().hex[:8])
    row, _ = guest_pass_issue.issue_sponsored_pass(sponsor, makerspace, guest)
    world._loan(makerspace, guest, status=HardwareRequest.Status.ISSUED, issued_at=valid_until - timedelta(hours=2))
    GuestPass.objects.filter(pk=row.pk).update(valid_from=valid_until - timedelta(hours=3), valid_until=valid_until)
    return guest_liability.record_outstanding_at_pass_end(now, makerspace=makerspace)


def pass_end(case, patch):
    from tests.hardware_requests import test_guest_lending_223 as world
    makerspace = world._space("r32d-pass-" + uuid4().hex[:8])
    world._incidents_on(makerspace)
    shared = makerspace
    end = case.bounds[1]
    probes = ((timedelta(), -EDGE, 0), (timedelta(days=100), timedelta(), 1), (timedelta(days=200), FORTNIGHT, 1), (timedelta(days=300), FORTNIGHT + EDGE, 0))
    for shift, delta, expected in probes:
        valid_until = end + shift
        assert _recorded(shared, valid_until, valid_until + delta) == expected, (case.name, shift, delta)


CASES = {key("hardware_requests.guest_liability", "record_outstanding_at_pass_end"): pass_end}
DATABASE_CASES = set(CASES)
