"""Round 11 lane ``mp`` shape 2 (decision 760): presence sessions listed by ``expires_at > now``.

One table row per function (operation key -> how to call it and what to compare); ONE builder stores a session
ending at the scenario day's end (next local midnight in New York), runs the REAL function with the clock at
``end - 1us``, ``end`` and ``end + 1us`` and asserts: live strictly before the instant, gone at it and after,
an ended session or another member/tenant never counts.
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round10_expiry_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import key

# key -> (call(invoke, world, at, patch) -> list of session pks)
TABLE = {
    key("presence.services_claim", "_active_sessions"):
        lambda invoke, world, at, patch: [row.pk for row in invoke(world.actor, world.space, at)],
    key("presence.services", "current_session"):
        lambda invoke, world, at, patch: (freeze(patch, at), [
            row.pk for row in [invoke(world.actor, world.space)] if row is not None])[1],
}


def session(world, start, end, **values):
    from apps.presence.models import PresenceSession

    return PresenceSession.objects.create(account=world.actor, member=world.actor, makerspace=world.space,
                                          status="visiting", started_at=start, expires_at=end, **values)


def builder(call):
    def exercise(invoke, case, patch):
        world, stranger = seed_world(case.now), seed_world(case.now)
        start, end = case.bounds
        live = session(world, start, end)
        session(stranger, start, end)
        for at, expected in zip(edges(case), ([live.pk], [], []), strict=True):
            assert call(invoke, world, at, patch) == expected, at
        live.ended_at = start
        live.save(update_fields=["ended_at"])
        assert call(invoke, world, edges(case)[0], patch) == []  # an ended session never counts
    return exercise


CASES = {operation: callable_case(operation, builder(call)) for operation, call in TABLE.items()}
DATABASE_CASES = set(CASES)
