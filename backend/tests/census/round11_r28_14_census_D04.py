"""Round 28 shard 14 (decisions 627, 760): organiser digest and join follow-up sweeps on the ``tests/events`` helpers (real spaces, real events / registrations), New York space.

* ``approval_digest.send_for_space``     a sign-up waits for approval only while its event has not ended (``ends_at > now``, strict): the digest reaches the organiser up to one microsecond before the end, never at it
* ``join_followup.send_join_followups``  the follow-up window is ``[now - delay - 14 d, now - delay]`` on the event END, inclusive on both edges; the sweep runs per tenant (autocommit, ``TRANSACTIONAL_CASES``)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
_E = "events."


def digest(invoke, case, patch):
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.l2_local.helpers import on
    from tests.l2_local.test_approval_digest import pending_space
    end = case.bounds[1]
    space, staff, event = pending_space()
    on(space, "events.approval_digest")
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    space = Makerspace.objects.get(pk=space.pk)
    Event.objects.filter(pk=event.pk).update(starts_at=end - DAY, ends_at=end, registration_cutoff_at=None)
    for at, sent in zip((end - EDGE, end, end + EDGE), (1, 0, 0), strict=True):
        got = invoke(space, now=at)
        assert got == sent, (case.name, at, got)


def followups(invoke, case, patch):
    from apps.events.models import EventRegistration
    from apps.makerspaces.models import CommunityPolicy, Makerspace
    from apps.events import join_followup
    from tests.events.checkin_helpers import make_event, register
    from tests.events.test_join_funnel_223 import _world
    from tests.makerspaces.test_membership_j1 import user
    end = case.bounds[1]
    space = _world("jfr-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    CommunityPolicy.objects.create(makerspace=space, join_followup_enabled=True, join_followup_delay_hours=24)
    visitor = user("jfr-" + uuid4().hex[:8])
    event = make_event(space, starts_at=end - 3 * HOUR, ends_at=end)
    register(event, visitor, status=EventRegistration.Status.ATTENDED)
    sent = []
    patch.setattr(join_followup, "notify_join_followup", lambda row: sent.append(row.member_id))
    lower, upper = end + 24 * HOUR, end + 24 * HOUR + 14 * DAY
    for edge, wanted in ((lower, (0, 1, 1)), (upper, (1, 1, 0))):
        for at, count in zip((edge - EDGE, edge, edge + EDGE), wanted, strict=True):
            del sent[:]
            assert invoke(now=at) == count and sent == [visitor.pk] * count, (case.name, edge, at)


CASES = {
    key(_E + "approval_digest", "send_for_space"): callable_case(key(_E + "approval_digest", "send_for_space"), digest),
    key(_E + "join_followup", "send_join_followups"): callable_case(key(_E + "join_followup", "send_join_followups"), followups),
}
DATABASE_CASES = {key(_E + "approval_digest", "send_for_space")}
TRANSACTIONAL_CASES = {key(_E + "join_followup", "send_join_followups")}
