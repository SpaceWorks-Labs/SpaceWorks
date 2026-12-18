"""Round 21 shard 05 (decisions 627, 760, 898): hackathon team moderation on the r17 admission world (``round11_r17_world.admission_world``), New York space.

* ``team_moderation.reopen``  the reopened roster window ends at ``min(event end, now + 1 hour)`` (elapsed hour, decision 898 family), asserted exactly at all three clocks
  with a far event end and with an event that ends 30 minutes after the clock
"""
from datetime import timedelta
from uuid import uuid4

from django.db import connection, transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r17_world_census_D04 import DAY, admission_world, offered, probes
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key


def _team(w):
    """A forming team whose leader holds an ACTIVE membership in the same transaction (the deferred leader guard), like ``seed_programme``."""
    from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
    leader = w.new_member()
    application = offered(w, state="confirmed", member=leader, rsvp_due_at=None)
    with transaction.atomic():
        team = HackathonTeam.objects.create(event=w.event, leader=leader, name="Census " + uuid4().hex[:6],
                                            normalized_name="census " + uuid4().hex[:6])
        HackathonTeamMember.objects.create(event=w.event, team=team, application=application, member=leader, creator=leader,
                                           state="active", joined_at=w.end - DAY)
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    return team


def reopen(invoke, case, patch):
    from apps.events.models import Event
    w = admission_world(case, patch)
    for at in probes(case)[1]:
        for ends_at, expected in ((at + 30 * DAY, at + timedelta(hours=1)), (at + timedelta(minutes=30), at + timedelta(minutes=30))):
            Event.objects.filter(pk=w.event.pk).update(ends_at=ends_at, starts_at=at - DAY)
            team = _team(w)
            freeze(patch, at)
            data = {"operation_id": uuid4(), "expected_version": team.version, "reason_code": "census_reopen"}
            got = invoke(event_id=w.event.pk, team_id=team.pk, actor=w.owner, data=data)
            got.refresh_from_db()
            assert (got.state, got.roster_reopened_until) == ("forming", expected), (case.name, at, ends_at, got.roster_reopened_until)


_R = key("events.hackathons.team_moderation", "reopen")
CASES = {_R: callable_case(_R, reopen)}
DATABASE_CASES = set(CASES)
