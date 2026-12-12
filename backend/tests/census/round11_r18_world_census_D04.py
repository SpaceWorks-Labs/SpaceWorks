"""Round 18 shared worlds (decision 760 rules; D04 round 18): the NEW feature lanes' time operations, built in a NON-UTC space.

* ``oracle_midnight(day)``  New York local midnight of a date as a UTC instant (an independent ``ZoneInfo`` oracle, never the product's helpers).
* ``member_world(case)``    ``mk_world`` + the member's membership with ``created_at`` / term end settable, and ``born_on(local_day, years)``
                            (a join-form answer whose birthday falls on ``local_day`` so the age flips exactly at local midnight).
* ``probes(case)``          ``(start, end)`` of the scenario's local day and the clocks ``start-1us``, ``start``, ``end-1us``, ``end``.
"""
import json
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.round11_mk_world_census_D04 import mk_world, stamp
from tests.census.scenarios_census_D04 import EDGE

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
AGE = 28  # 1996 is a leap year, so a 29 February birthday exists on the leap_end scenario


def oracle_midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY).astimezone(dt_timezone.utc)


def probes(case):
    start, end = case.bounds
    return start, end, (start - EDGE, start, end - EDGE, end)


def member_world(case):
    from apps.makerspaces.models import MakerspaceMembership
    world = mk_world(case)
    membership = MakerspaceMembership.objects.get(user=world.member, makerspace=world.space)
    return NS(world=world, space=world.space, member=world.member, membership=membership, term=world.term, plan=world.plan)


def set_joined(w, at):
    stamp(w.membership, created_at=at)
    w.membership.refresh_from_db()


def set_term_end(w, at):
    stamp(w.term, starts_at=at - 400 * DAY, ends_at=at)  # a term cannot end before it starts


def born_on(w, local_day, years=AGE):
    """A join-form answer: born ``years`` before ``local_day`` (same month and day), so the member turns ``years`` ON that local day."""
    from apps.makerspaces.models import MembershipRequest
    snapshot = {"answers": [{"id": "dob", "label": "DOB", "type": "date_of_birth",
                             "value": f"{local_day.year - years}-{local_day.month:02d}-{local_day.day:02d}"}]}
    return MembershipRequest.objects.create(makerspace=w.space, user=w.member, kind="request", state="active",
                                            requested_by=w.member, admission_managed=True,
                                            application_answers=json.dumps(snapshot))


def smart_group(w, definition):
    from apps.groupings.models import SmartGroup
    return SmartGroup(makerspace=w.space, name="census-" + str(abs(hash(json.dumps(definition, sort_keys=True)))), definition=definition)


def day_of(case):
    return case.date if isinstance(case.date, date) else date.fromisoformat(case.day)
