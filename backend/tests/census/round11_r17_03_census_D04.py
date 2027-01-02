"""Round 17 shard 03 (decisions 627, 760, 898): hackathon admission commands on the programme world (``round11_r17_world.admission_world``) and the prize claim window.

* ``admission_maintenance.expire_due``  an offer expires when ``rsvp_due_at <= now`` (INCLUSIVE)
* ``admission_maintenance.freeze_closed_applications``  answers lock only once ``now >= application_closes_at``
* ``admission_rsvp.rsvp``  an answer is refused with ``offer_expired`` when ``now >= rsvp_due_at`` (the deadline instant is already late)
* ``admission_rsvp.extend_rsvp``  a new deadline must be ``> now`` and ``<= min(event end, now + 30 days)``
* ``prize_claims.claim_deadline``  decision 627: the claim window is N CALENDAR days after the announcement in the space zone (wall time kept across DST), not N elapsed 24 h steps
"""
from datetime import datetime, timedelta, time, timezone as dt_timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r17_world_census_D04 import DAY, admission_world, offered, probes
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import key

_H = "events.hackathons."


def _cmd(version=1, **values):
    return {"operation_id": uuid4(), "expected_version": version, **values}


def expire_due(invoke, case, patch):
    """Two offers: A is due AT ``end``, B one microsecond later; each probe expires exactly the offers whose ``rsvp_due_at <= now`` (a row of an earlier probe is already gone)."""
    from tests.census.scenarios_census_D04 import EDGE
    w = admission_world(case, patch)
    first, second = offered(w, rsvp_due_at=w.end), offered(w, rsvp_due_at=w.end + EDGE)
    expected = ((0, "offered", "offered"), (1, "expired", "offered"), (1, "expired", "expired"))
    for at, (count, a, b) in zip(probes(case)[1], expected, strict=True):
        freeze(patch, at)
        assert invoke(event_id=w.event.pk) == count, (case.name, at)
        first.refresh_from_db(), second.refresh_from_db()
        assert (first.state, second.state) == (a, b), (case.name, at, first.state, second.state)


def freeze_closed(invoke, case, patch):
    from apps.events.hackathons.admission_models import HackathonConfig
    w = admission_world(case, patch)
    HackathonConfig.objects.filter(pk=w.config.pk).update(application_closes_at=w.end)
    for at, want in zip(probes(case)[1], (0, 1, 1), strict=True):
        offered(w, state="submitted")
        freeze(patch, at)
        got = invoke(event_id=w.event.pk)
        assert (got > 0) is bool(want), (case.name, at, got)


def rsvp(invoke, case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    w = admission_world(case, patch)
    for at, late in zip(probes(case)[1], (False, True, True), strict=True):
        member = w.new_member()
        row = offered(w, member=member, rsvp_due_at=w.end)
        freeze(patch, at)
        try:
            invoke(event_id=w.event.pk, actor=member, data=_cmd(row.version, decision="decline"))
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "offer_expired", (case.name, at, error.detail)
            refused = True
        assert refused is late, (case.name, at)
        row.refresh_from_db()
        assert row.state == ("offered" if late else "declined"), (case.name, at, row.state)


def extend_rsvp(invoke, case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    w = admission_world(case, patch)

    def attempt(at, deadline):
        row = offered(w, rsvp_due_at=at + DAY)
        freeze(patch, at)
        try:
            invoke(event_id=w.event.pk, application_id=row.pk, actor=w.owner,
                   data=_cmd(row.version, rsvp_due_at=deadline, reason_code="census"))
            return True
        except ProgrammeError as error:
            assert error.detail["code"] == "invalid_deadline", (case.name, at, error.detail)
            return False
    for at, ok in zip(probes(case)[1], (True, False, False), strict=True):
        assert attempt(at, w.end) is ok, (case.name, "lower", at)
    at = w.end - DAY
    assert attempt(at, at + timedelta(days=30)) is True, (case.name, "upper edge")
    assert attempt(at, at + timedelta(days=30, microseconds=1)) is False, (case.name, "upper edge + 1us")


def claim_deadline(invoke, case, patch):
    """Published at 12:00 local on the day BEFORE the scenario day, one claim day: due 12:00 local on the scenario day."""
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from apps.events.judging.models_results import EventResultRevision, ResultAnnouncement, ResultPublicationState
    from apps.events.models import Event
    tenant = tenants(mk_world(case))[0]
    zone = ZoneInfo("America/New_York")
    published = datetime.combine(case.date - DAY, time(12), tzinfo=zone).astimezone(dt_timezone.utc)
    event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=published + 90 * DAY,
                 ends_at=published + 91 * DAY)
    fill(HackathonProgrammeOptions, tenant.ctx, event=event, prize_claim_days=1)
    result = fill(EventResultRevision, tenant.ctx, event=event, version=1, finalized_at=published)
    announcement = fill(ResultAnnouncement, tenant.ctx, event=event, result=result, published_at=published)
    fill(ResultPublicationState, tenant.ctx, event=event, current_announcement=announcement)
    expected = datetime.combine(case.date, time(12), tzinfo=zone).astimezone(dt_timezone.utc)
    got = invoke(event)
    assert got == expected, (case.name, got, expected)
    if case.name in ("spring", "fall"):
        assert got - published != DAY, case.name  # 23 / 25 elapsed hours across the clock change, never a fixed 24 h


def _case(module, name, exercise):
    operation = key(module, name)
    return operation, callable_case(operation, exercise)


CASES = dict((
    _case(_H + "admission_maintenance", "expire_due", expire_due),
    _case(_H + "admission_maintenance", "freeze_closed_applications", freeze_closed),
    _case(_H + "admission_rsvp", "rsvp", rsvp),
    _case(_H + "admission_rsvp", "extend_rsvp", extend_rsvp),
    _case("events.judging.prize_claims", "claim_deadline", claim_deadline),
))
DATABASE_CASES = set(CASES)
