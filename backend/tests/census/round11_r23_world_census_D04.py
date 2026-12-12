"""Round 23 shared heavy worlds (decision 760 rules; D04 round 23, events): built from the events suites own fixtures, in a New York space.

* ``admission_world``           r17 world (contract doubles for the cross-lane ports) + ``make_team`` / ``set_window``.
* ``make_team(w, ...)``         a forming team whose leader holds an ACTIVE membership of a confirmed application (deferred leader guard satisfied).
* ``set_window(w, at, ...)``    event window ``[at - 1 day, ends)``, optional ``team_lock_at``; ``probes(case)`` = the three clocks around the day local midnight.
"""
from datetime import timedelta
from uuid import uuid4

from django.db import connection, transaction

from tests.census.round11_r17_world_census_D04 import DAY, admission_world, offered, probes
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE

HOUR = timedelta(hours=1)


def cmd(version=1, **values):
    return {"operation_id": uuid4(), "expected_version": version, **values}


def set_window(w, at, *, ends=None, lock=None, **config):
    from apps.events.hackathons.admission_models import HackathonConfig
    from apps.events.models import Event
    Event.objects.filter(pk=w.event.pk).update(starts_at=at - DAY, ends_at=ends or at + 30 * DAY)
    HackathonConfig.objects.filter(pk=w.config.pk).update(team_lock_at=lock, **config)


def make_team(w, *, leader=None, state="confirmed", rsvp_due_at=None, **values):
    from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
    leader = leader or w.new_member()
    application = offered(w, state=state, member=leader, rsvp_due_at=rsvp_due_at)
    name = "Census " + uuid4().hex[:8]
    with transaction.atomic():
        team = HackathonTeam.objects.create(event=w.event, leader=leader, name=name, normalized_name=name.casefold(), **values)
        HackathonTeamMember.objects.create(event=w.event, team=team, application=application, member=leader, creator=leader,
                                           state="active", joined_at=w.end - DAY)
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    return team, leader, application


def register(application, status="registered"):
    from apps.events.models import EventRegistration
    EventRegistration.objects.filter(pk=application.registration_id).update(status=status)


__all__ = ["DAY", "EDGE", "HOUR", "admission_world", "cmd", "freeze", "make_team", "offered", "probes", "register", "set_window"]
