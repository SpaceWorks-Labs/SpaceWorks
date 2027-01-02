"""Round 21 shard 08 (decisions 627, 760): mentor round diagnostics on the r17 programme world (``round11_r17_world.help_world``), New York space.

* ``diagnostics.project``  a mentor counts as active only while ``start <= now < end`` of an availability window (END EXCLUSIVE); a round lease holds the visit only while
  ``expires_at > now`` (STRICT) and a long visit nudge reports the elapsed whole minutes
* ``round_board.project``  a team is ``busy`` for another mentor while the lease's ``expires_at > now`` (STRICT), ``due`` at the expiry instant
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r17_world_census_D04 import DAY, help_world, probes
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_M = "events.mentoring."


def _windows(w, *spans):
    """``spans[i]`` = (start, end) of mentor ``i``'s availability."""
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.mentoring.models import MentorProfile
    for role, (start, end) in zip(w.roles, spans, strict=True):
        window = [{"starts_at": start.isoformat(), "ends_at": end.isoformat()}]
        EventRoleAssignment.objects.filter(pk=role.pk).update(availability=window)
        MentorProfile.objects.filter(assignment=role).update(availability=window)


def _far(w):
    return (w.end - 30 * DAY, w.end + 30 * DAY)


def _lease(w, round_, mentor, *, expires_at, started_at):
    from apps.events.mentoring.models import MentorRoundLock
    return fill(MentorRoundLock, w.ctx, event=w.event, makerspace=w.space, team=w.team, round=round_, mentor=w.roles[mentor],
                lease_uuid=uuid4(), generation=1, expires_at=expires_at, heartbeat_at=started_at, started_at=started_at)


def _round(w, index):
    from apps.events.mentoring.models import MentorRound
    return fill(MentorRound, w.ctx, event=w.event, makerspace=w.space, index=index, key=f"r21-{index}-{uuid4().hex[:6]}", label="Census round",
                opens_at=w.end - 2 * DAY, closes_at=w.end + 2 * DAY, state="closed")


def project(invoke, case, patch):
    w = help_world(case, patch)
    _windows(w, (w.end - DAY, w.end), _far(w))  # mentor 0 goes off shift AT ``end``
    for at, active in zip(probes(case)[1], (2, 1, 1), strict=True):
        freeze(patch, at)
        assert invoke(event=w.event)["active_mentors"] == active, (case.name, "shift end", at)
    _windows(w, _far(w), _far(w))
    lease = _lease(w, _round(w, 1), 1, expires_at=w.end, started_at=w.end - timedelta(minutes=20))
    for at, visit in zip(probes(case)[1], (True, False, False), strict=True):
        freeze(patch, at)
        nudges = invoke(event=w.event)["nudges"]
        want = [{"mentor_assignment_id": w.roles[1].pk, "reason": "long_visit", "minutes": int((at - lease.started_at).total_seconds() // 60)}]
        assert (nudges == want) if visit else (nudges == []), (case.name, "lease expiry", at, nudges)


def board(invoke, case, patch):
    w = help_world(case, patch)
    _windows(w, _far(w), _far(w))
    round_ = _round(w, 1)
    _lease(w, round_, 1, expires_at=w.end, started_at=w.end - timedelta(minutes=5))
    for at, state in zip(probes(case)[1], ("busy", "due", "due"), strict=True):
        freeze(patch, at)
        cards = invoke(actor=w.mentors[0], event=w.event, round=round_)["teams"]
        assert [card["visit_state"] for card in cards] == [state], (case.name, at, cards)


_CASES = {("diagnostics", "project"): project, ("round_board", "project"): board}
CASES = {key(_M + module, name): callable_case(key(_M + module, name), run) for (module, name), run in _CASES.items()}
DATABASE_CASES = set(CASES)
