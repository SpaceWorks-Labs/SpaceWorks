"""Round 23 shard 03 (decisions 627, 760): hackathon admission commands on the r17 admission world (New York space).

* ``admission_workflow.save_application``  a submission is refused with ``applications_closed`` when ``now >= application_closes_at``; the accepted one is stamped with the exact clock
* ``admission_config.update``              programme deadlines must fit the event: ``team_lock_at == event end`` is accepted, one microsecond later is ``invalid_window``;
                                           a window whose close equals its opening is refused
* ``admission_dates.review_date``          the reviewed date is the EVENT-zone calendar date of ``starts_at`` (an event starting 22:00 local is that local day, not the next UTC day)
* ``admission_transactions.owner_standing`` an invitation expiring AT the clock gives no object standing (404), one microsecond earlier it does
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_census_D04 import (
    DAY, EDGE, admission_world, cmd, freeze, make_team, offered, probes, register, set_window)
from tests.census.scenarios_census_D04 import key

_H = "events.hackathons."


def _body(w):
    return cmd(0, event_date_revision=w.event.event_date_revision, form={"schema_version": 2, "form_id": "application", "revision": 1},
               answers={}, save_choices={}, saved_detail_versions={}, derivations={}, coc={"revision": 1, "accepted": True})


def save_application(invoke, case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.models import Event
    w = admission_world(case, patch)
    set_window(w, w.end, application_closes_at=w.end)
    Event.objects.filter(pk=w.event.pk).update(starts_at=w.end + DAY, ends_at=w.end + 30 * DAY)
    w.event.refresh_from_db()
    for at, closed in zip(probes(case)[1], (False, True, True), strict=True):
        member = w.new_member()
        freeze(patch, at)
        try:
            app, status = invoke(event=w.event, actor=member, payload=_body(w), submit=True)
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "applications_closed", (case.name, at, error.detail)
            refused = True
        assert refused is closed, (case.name, at)
        if not refused:
            assert (status, app.submitted_at) == (201, at), (case.name, at, status, app.submitted_at)


def config_update(invoke, case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.admission_models import HackathonConfig
    w = admission_world(case, patch)
    set_window(w, w.end, ends=w.end + 3 * DAY)
    ends = w.end + 3 * DAY

    def attempt(**values):
        config = HackathonConfig.objects.get(pk=w.config.pk)
        try:
            invoke(event_id=w.event.pk, actor=w.owner, data=cmd(config.version, **values))
            return None
        except ProgrammeError as error:
            return error.detail["code"]
    assert attempt(team_lock_at=ends) is None, (case.name, "lock at event end")
    assert attempt(team_lock_at=ends + EDGE) == "invalid_window", (case.name, "lock after event end")
    assert attempt(application_opens_at=w.end, application_closes_at=w.end) == "invalid_window", (case.name, "empty window")
    assert attempt(application_opens_at=w.end - DAY, application_closes_at=w.end) is None, (case.name, "valid window")
    assert attempt(submission_deadline=ends + EDGE) == "invalid_window", (case.name, "deadline after event end")


def review_date(invoke, case, patch):
    from apps.events.models import Event
    w = admission_world(case, patch)
    from apps.events.hackathons import admission_ports
    patch.setattr(type(admission_ports.ports().forms), "date_review_locked", lambda self, **kwargs: None, raising=False)
    starts = w.end - timedelta(hours=2)  # 22:00 New York on the scenario day = the NEXT calendar day in UTC
    Event.objects.filter(pk=w.event.pk).update(starts_at=starts, ends_at=starts + 3 * DAY, timezone_name="America/New_York")
    w.event.refresh_from_db()
    local = starts.astimezone(ZoneInfo("America/New_York")).date()
    assert local != starts.date(), case.name
    for as_of, ok in ((local, True), (starts.date(), False)):
        member = w.new_member()
        app = offered(w, member=member)
        data = cmd(app.version, confirmed=True, event_date_revision=w.event.event_date_revision, as_of_date=as_of)
        try:
            got = invoke(event_id=w.event.pk, actor=member, data=data)
            accepted = got.date_review_required is False
        except Exception as error:
            assert getattr(error, "detail", {}).get("code") == "event_date_changed", (case.name, error)
            accepted = False
        assert accepted is ok, (case.name, as_of)


def owner_standing(invoke, case, patch):
    from django.http import Http404
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.team_invitations import digest
    from apps.events.hackathons.team_models import HackathonTeamInvite
    w = admission_world(case, patch)
    set_window(w, w.end)
    team, leader, _ = make_team(w)
    member = w.new_member()
    register(offered(w, state="confirmed", member=member, rsvp_due_at=None))
    HackathonTeamInvite.objects.create(team=team, token_digest=digest("tok", purpose="token"), expires_at=w.end, created_by=leader)
    for at, dead in zip(probes(case)[1], (False, True, True), strict=True):
        freeze(patch, at)
        try:
            invoke(w.event, member, f"teams.accept:{team.pk}", {"token": "tok"})
            refused = False
        except (Http404, ProgrammeError):
            refused = True
        assert refused is dead, (case.name, at)


def _case(module, name, exercise):
    operation = key(_H + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict((
    _case("admission_workflow", "save_application", save_application),
    _case("admission_config", "update", config_update),
    _case("admission_dates", "review_date", review_date),
    _case("admission_transactions", "owner_standing", owner_standing),
))
DATABASE_CASES = set(CASES)
