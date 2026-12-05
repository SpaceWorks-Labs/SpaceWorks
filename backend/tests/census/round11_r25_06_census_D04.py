"""Round 25 shard 06 (decisions 627, 760): the venue-fee retry sweep over real persisted fees, New York space; only the charge itself is recorded (a double), never the sweep's own selection.

* ``venue_fee_retry.retry_unraised_venue_fees``  a configured fee is retried only when ``updated_at < now - 10 min`` (a fee touched exactly 10 minutes ago waits) AND ``event.ends_at > now`` (an event that ends exactly now is over)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY, GRACE = timedelta(days=1), timedelta(minutes=10)
_E = "events."


def _fee(case, space, member, *, ends, updated):
    from apps.events.models import EventVenueFee
    from tests.events.checkin_helpers import make_event
    event = make_event(space, title="Fee " + uuid4().hex[:6], starts_at=ends - 2 * timedelta(hours=1), ends_at=ends)
    fee = EventVenueFee.objects.create(makerspace=space, event=event, payer=member, mode="custom", amount=5)
    EventVenueFee.objects.filter(pk=fee.pk).update(updated_at=updated)
    return event, fee


def retry(scenario, patch):
    from apps.events import venue_fee_retry, venue_fees
    from apps.makerspaces.models import Makerspace
    from tests.events.checkin_helpers import make_member, make_space
    end = scenario.bounds[1]
    space = make_space("fee-" + uuid4().hex[:8])
    space.enabled_features = [*space.enabled_features, "events.venue_fees"]
    space.save(update_fields=["enabled_features"])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    member = make_member(space, "payer" + uuid4().hex[:6])
    charged = []
    patch.setattr(venue_fees, "charge", lambda event, actor=None: charged.append(event.pk))
    for at, expected in ((end - EDGE, True), (end, False), (end + EDGE, False)):  # the event ends at ``end``
        event, _ = _fee(scenario, space, member, ends=end, updated=end - DAY)
        charged.clear()
        freeze(patch, at)
        counts = venue_fee_retry.retry_unraised_venue_fees()
        assert (event.pk in charged) is expected and counts["failed"] == 0, (scenario.name, at, charged, counts)
    for stale, expected in ((GRACE, False), (GRACE + EDGE, True), (GRACE - EDGE, False)):  # last touched ``stale`` before the sweep
        event, _ = _fee(scenario, space, member, ends=end + 2 * DAY, updated=end - stale)
        charged.clear()
        freeze(patch, end)
        assert venue_fee_retry.retry_unraised_venue_fees()["failed"] == 0
        assert (event.pk in charged) is expected, (scenario.name, stale, charged)


CASES = {key(_E + "venue_fee_retry", "retry_unraised_venue_fees"): retry}
DATABASE_CASES = set(CASES)
