"""Round 10 (CENSUS-CLOSE): persisted-world family for the ``expires_at__gt`` lookups.

Shape: a stored row has an absolute ``expires_at`` and the function asks the database whether it is still
live at ``now``. Contract (the same one every earlier liveness family documents): live strictly BEFORE the
instant (``expires_at > now``), dead AT it and after, so the boundary is a single microsecond and never a
local day. Each witness stores the row at the scenario day's end (``end``: the next local midnight in New
York, a different instant from the UTC midnight in all five scenarios), runs the REAL function with the
clock at ``end - 1us``, ``end`` and ``end + 1us``, and compares with literals. A row that belongs to
another tenant/account must never change the answer (scoping), and a row without an expiry is the
documented "never expires" case where the function supports it.
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE, key


def edges(case):
    end = case.bounds[1]
    return (end - EDGE, end, end + EDGE)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def handle_reservation(case, invoke, patch):
    """``name_available``: a retired handle's reservation blocks the name until its expiry instant."""
    from apps.makerspaces.models_profiles import PublicHandleRedirect

    world, start, end = seed_world(case.now), case.bounds[0], case.bounds[1]
    PublicHandleRedirect.objects.create(makerspace=world.space, handle="census-reserved", released_at=start,
                                        expires_at=end)
    for at, available in zip(edges(case), (False, True, True), strict=True):
        assert invoke("census-reserved", now=at) is available, at
    assert invoke("CENSUS-RESERVED", now=end - EDGE) is False  # case-insensitive reservation
    assert invoke("census-other", now=end - EDGE) is True
    assert PublicHandleRedirect.objects.count() == 1  # a read never writes


def release_cooldown(case, invoke, patch):
    """``in_release_cooldown``: the thirty-day wait ends exactly at the stored instant, per account."""
    from apps.makerspaces.models_profiles import PublicHandleRedirect

    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    PublicHandleRedirect.objects.create(user=world.actor, handle="census-released", released_at=start, expires_at=end)
    for at, waiting in zip(edges(case), (True, False, False), strict=True):
        assert invoke(world.actor, now=at) is waiting, at
        assert invoke(stranger.actor, now=at) is False, at  # another account's wait is never mine
    freeze(patch, end - EDGE)  # the default clock path
    assert invoke(world.actor) is True
    freeze(patch, end)
    assert invoke(world.actor) is False


def machine_grants(case, invoke, patch):
    """``live_grants_for``: an expiring grant is listed strictly before its expiry; a grant without one never ends."""
    from apps.machines.models import MachineAccessGrant, MachineType

    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    space, member = world.space, world.actor
    timed_type = MachineType.objects.create(makerspace=space, name="Census timed", slug="census-timed")
    open_type = MachineType.objects.create(makerspace=space, name="Census open", slug="census-open")
    other_type = MachineType.objects.create(makerspace=stranger.space, name="Census foreign", slug="census-foreign")
    timed = MachineAccessGrant.objects.create(makerspace=space, member=member, machine_type=timed_type,
                                              granted_at=start, expires_at=end)
    forever = MachineAccessGrant.objects.create(makerspace=space, member=member, machine_type=open_type,
                                                granted_at=start)
    MachineAccessGrant.objects.create(makerspace=stranger.space, member=member, machine_type=other_type,
                                      granted_at=start, expires_at=end + timedelta(days=1))
    revoked_type = MachineType.objects.create(makerspace=space, name="Census revoked", slug="census-revoked")
    MachineAccessGrant.objects.create(makerspace=space, member=member, machine_type=revoked_type, granted_at=start,
                                      expires_at=end + timedelta(days=1), revoked_at=start)
    for at, live in zip(edges(case), ({timed.pk, forever.pk}, {forever.pk}, {forever.pk}), strict=True):
        assert {row.pk for row in invoke(member, space.pk, now=at)} == live, at


def session_rows(user, start, end):
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    def row(jti, expires_at):
        return OutstandingToken.objects.create(user=user, jti=jti, token="", created_at=start, expires_at=expires_at)

    tag = uuid4().hex  # the jti is globally unique, and two accounts each hold a pair
    live, revoked = row(f"session:census-live-{tag}", end), row(f"session:census-revoked-{tag}", end)
    BlacklistedToken.objects.create(token=revoked)
    return live, revoked


def active_session_list(case, invoke, patch):
    """``active_sessions``: browser sessions are listed strictly before their expiry and never when revoked."""
    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    live, _ = session_rows(world.actor, start, end)
    session_rows(stranger.actor, start, end)
    for at, listed in zip(edges(case), ([live.pk], [], []), strict=True):
        freeze(patch, at)
        assert [row.pk for row in invoke(world.actor)] == listed, at


def session_validation(case, invoke, patch):
    """``validate_session``: a live marker authenticates before its expiry; at and after it the session is revoked."""
    from rest_framework.exceptions import AuthenticationFailed

    world = seed_world(case.now)
    start, end = case.bounds
    live, revoked = session_rows(world.actor, start, end)
    for at, valid in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        if valid:
            assert invoke(world.actor, {"sid": live.jti}).pk == live.pk, at
            continue
        try:
            invoke(world.actor, {"sid": live.jti})
        except AuthenticationFailed as error:
            assert error.get_codes() == "session_revoked", at
        else:
            raise AssertionError(("expired session accepted", at))
    freeze(patch, end - EDGE)
    try:
        invoke(world.actor, {"sid": revoked.jti})
    except AuthenticationFailed as error:
        assert error.get_codes() == "session_revoked"
    else:
        raise AssertionError("blacklisted session accepted")


_WITNESSES = (
    ("makerspaces.public_profile_handles", "name_available", handle_reservation),
    ("makerspaces.public_profile_handles", "in_release_cooldown", release_cooldown),
    ("machines.access_grants", "live_grants_for", machine_grants),
    ("accounts.web_sessions", "active_sessions", active_session_list),
    ("accounts.web_sessions", "validate_session", session_validation),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES)
