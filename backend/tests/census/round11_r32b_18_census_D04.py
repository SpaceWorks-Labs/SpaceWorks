"""Round 32 lane B shard 18 (decisions 627, 760, 1016): a speaking contribution counts on a member's public history once ``occurred_at <= now`` (inclusive).

The events-owned seam ``apps.events.speaker_history.contributions_for`` (account linkage and tenant provenance live there) is a NAMED STAND-IN returning one contribution whose ``occurred_at`` is the scenario's
local midnight; the event is a real published, public, listed event of a servable space with Events on. The three rows below own the comparison and the visibility gate, not the seam.

* ``profile_history_speaking.speaking_contributions``  listed from ``occurred_at`` onward, absent one microsecond earlier.
* ``profile_achievements._speaking``  yields a ``speaker`` row from ``occurred_at`` onward.
* ``profile_history_public._scope_badges``  badges the event ``SPOKE`` from ``occurred_at`` onward (events history switched on for speaking only).
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key


def seam(case, patch):
    from tests.events.checkin_helpers import make_event
    own, _ = tenants(mk_world(case))
    end = case.bounds[1]
    event = make_event(own.space, title="Talk", starts_at=end - timedelta(hours=3), ends_at=end - timedelta(hours=2))
    stub = NS(event=event, occurred_at=end)
    patch.setattr("apps.events.speaker_history.contributions_for", lambda user, space: [stub])
    return own, end, event


def probes(end):
    return ((end - EDGE, False), (end, True), (end + EDGE, True))


def speaking(case, patch):
    from apps.makerspaces.profile_history_speaking import speaking_contributions
    own, end, _event = seam(case, patch)
    profile = NS(membership=NS(user=own.member, makerspace=own.space))
    for at, present in probes(end):
        freeze(patch, at)
        assert bool(speaking_contributions(profile)) is present, (case.name, at)


def achievements(case, patch):
    from apps.makerspaces.profile_achievements import _speaking
    own, end, _event = seam(case, patch)
    for at, present in probes(end):
        freeze(patch, at)
        assert bool(list(_speaking(own.member, [own.space.pk]))) is present, (case.name, at)


def badges(case, patch):
    from apps.makerspaces.profile_history_public import _scope_badges
    own, end, event = seam(case, patch)
    scope = NS(membership=NS(user=own.member, makerspace=own.space, makerspace_id=own.space.pk), show_speaking=True, show_events=False)
    for at, present in probes(end):
        freeze(patch, at)
        found = {}
        _scope_badges(scope, found)
        assert (found == {event.pk: "SPOKE"}) is present and (present or found == {}), (case.name, at, found)


CASES = {
    key("makerspaces.profile_history_speaking", "speaking_contributions"): speaking,
    key("makerspaces.profile_achievements", "_speaking"): achievements,
    key("makerspaces.profile_history_public", "_scope_badges"): badges,
}
DATABASE_CASES = set(CASES)
