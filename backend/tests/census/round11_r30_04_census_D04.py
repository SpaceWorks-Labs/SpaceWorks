"""Round 30 shard 04 (decisions 627, 760, 1012): events notification live-source check, real function body, no database.

* ``notification_sources.reminder_eligible``  a queued reminder stays eligible only while the event starts strictly AFTER now (``starts_at <= now`` refuses, so the start instant itself is
  too late) and only while the stored ``starts_at`` still equals the event's current start (a reschedule by one microsecond voids it). The later owner / registration checks are
  observed through the first of them, ``_owner_allowed``, which is reached exactly when the time checks passed.
"""
from types import SimpleNamespace as NS

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def reminder_eligible(case, patch):
    from apps.events import notification_envelopes, notification_sources
    from apps.events.models import Event
    start = case.bounds[1]
    reached = []
    event = NS(status=Event.Status.PUBLISHED, starts_at=start)
    patch.setattr(notification_sources, "_event", lambda envelope: event)
    patch.setattr(notification_envelopes, "_owner_allowed", lambda space, event_id: reached.append(1) or False)
    envelope = NS(audience="requester", makerspace=NS(pk=1), event="reminder", context={"starts_at": start.isoformat()})
    for at, passes in ((start - EDGE, True), (start, False), (start + EDGE, False)):
        freeze(patch, at)
        del reached[:]
        assert notification_sources.reminder_eligible(envelope) is False  # the double owner check refuses, only the route differs
        assert bool(reached) is passes, (case.name, at)
    freeze(patch, start - EDGE)
    for stale in (start - EDGE, start + EDGE):  # the queued start no longer matches the event's start
        del reached[:]
        stale_envelope = NS(audience="requester", makerspace=NS(pk=1), event="reminder", context={"starts_at": stale.isoformat()})
        assert notification_sources.reminder_eligible(stale_envelope) is False and not reached, (case.name, stale)
    event.status = Event.Status.CANCELLED
    del reached[:]
    assert notification_sources.reminder_eligible(envelope) is False and not reached, case.name


CASES = {key("events.notification_sources", "reminder_eligible"): reminder_eligible}
