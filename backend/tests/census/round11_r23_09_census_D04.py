"""Round 23 shard 09 (decisions 627, 760): hackathon admission decisions, waitlist promotion, cohort seal and eligibility repair on the r17 admission world, New York space.

* ``admission_decisions.release_decision_locked``  (via ``promote_waiters``) an offer is refused ``applications_closed`` once ``now >= event.ends_at``; a released offer stamps ``offered_at = now`` and
                                                   ``rsvp_due_at = now + rsvp_days`` ELAPSED days
* ``admission_promotion.promote_locked``           (via ``resume_waitlist``) the sweep is a no-op at ``now >= event.ends_at`` (no cursor row is created), and runs just before it
* ``team_lifecycle.eligibility_changed_locked``    (via ``admission_rsvp.rsvp`` decline) a member leaving a team is removed before ``team_lock_at`` and the team is FLAGGED from the lock instant
* ``admission_cohorts.seal_locked``                (via ``team_lifecycle.lock`` in team-together mode) a cohort can be sealed only while applications are open (``now < application_closes_at``)
"""
from datetime import timedelta

from tests.census.round11_r23_world_census_D04 import (
    DAY, admission_world, cmd, freeze, make_team, offered, probes, set_window)
from tests.census.scenarios_census_D04 import key

_H = "events.hackathons."


def _code(error):
    detail = getattr(error, "detail", None)
    return detail.get("code") if isinstance(detail, dict) else None


def promote_waiters(scenario, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.admission_maintenance import promote_waiters as command
    from apps.events.hackathons.admission_models import HackathonConfig
    from apps.events.models import Event
    w = admission_world(scenario, patch)
    Event.objects.filter(pk=w.event.pk).update(starts_at=w.end - DAY, ends_at=w.end, capacity=50)
    for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
        app = offered(w, state="waitlisted", offered_at=None, rsvp_due_at=None, queue_position_at=at - DAY)
        config = HackathonConfig.objects.get(pk=w.config.pk)
        freeze(patch, at)
        try:
            command(event_id=w.event.pk, actor=w.owner, data=cmd(config.version))
            refused = False
        except ProgrammeError as error:
            assert _code(error) == "applications_closed", (scenario.name, at, error.detail)
            refused = True
        assert refused is closed, (scenario.name, at)
        app.refresh_from_db()
        if refused:
            assert app.state == "waitlisted", (scenario.name, at, app.state)
        else:
            assert (app.state, app.offered_at, app.rsvp_due_at) == ("offered", at, at + timedelta(days=config.rsvp_days)), (scenario.name, at, app.state)


def resume_waitlist(scenario, patch):
    from apps.events.hackathons.admission_maintenance import resume_waitlist as command
    from apps.events.hackathons.admission_models import AdmissionWaitlistSweep
    from apps.events.models import Event
    w = admission_world(scenario, patch)
    patch.setattr("apps.events.hackathons.admission_promotion.admission_enabled", lambda space: True)
    Event.objects.filter(pk=w.event.pk).update(starts_at=w.end - DAY, ends_at=w.end)
    offered(w, state="waitlisted", offered_at=None, rsvp_due_at=None, queue_position_at=w.end - DAY)
    for at, live in zip(probes(scenario)[1], (True, False, False), strict=True):
        AdmissionWaitlistSweep.objects.filter(event=w.event).delete()
        freeze(patch, at)
        result = command(event_id=w.event.pk)
        assert AdmissionWaitlistSweep.objects.filter(event=w.event).exists() is live, (scenario.name, at, result)
        assert live or result == {"offered": 0, "skipped": []}, (scenario.name, at, result)


def eligibility(scenario, patch):
    from apps.events.hackathons.admission_rsvp import rsvp
    from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
    w = admission_world(scenario, patch)
    set_window(w, w.end - 2 * DAY, ends=w.end + 30 * DAY, lock=w.end)
    for at, flagged in zip(probes(scenario)[1], (False, True, True), strict=True):
        team, leader, application = make_team(w, state="offered", rsvp_due_at=w.end + 30 * DAY)
        application.refresh_from_db()
        freeze(patch, at)
        rsvp(event_id=w.event.pk, actor=leader, data=cmd(application.version, decision="decline"))
        team = HackathonTeam.objects.get(pk=team.pk)
        member = HackathonTeamMember.objects.get(team=team, member=leader)
        assert team.eligibility_issue is flagged, (scenario.name, at, team.eligibility_issue)
        assert member.state == ("active" if flagged else "removed"), (scenario.name, at, member.state)


def seal(scenario, patch):
    from apps.events.hackathons import team_lifecycle
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.admission_models import HackathonApplicationCohort
    w = admission_world(scenario, patch)
    for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
        set_window(w, w.end - 2 * DAY, ends=w.end + 30 * DAY, application_closes_at=w.end, team_mode="team_together", team_min=1, team_max=4)
        team, leader, application = make_team(w, state="submitted")
        application.refresh_from_db()
        freeze(patch, at)
        try:
            team_lifecycle.lock(event_id=w.event.pk, team_id=team.pk, actor=leader, data=cmd(team.version))
            refused = False
        except ProgrammeError as error:
            assert _code(error) == "applications_closed", (scenario.name, at, error.detail)
            refused = True
        assert refused is closed, (scenario.name, at)
        cohort = HackathonApplicationCohort.objects.filter(team=team).first()  # a refused seal rolls the whole command back
        if refused:
            assert cohort is None or cohort.sealed_at is None, (scenario.name, at)
        else:
            assert cohort.sealed_at == at and cohort.state in ("submitted", "offered"), (scenario.name, at, cohort.state)  # auto review may offer at once


CASES = {
    key(_H + "admission_decisions", "release_decision_locked"): promote_waiters,
    key(_H + "admission_promotion", "promote_locked"): resume_waitlist,
    key(_H + "team_lifecycle", "eligibility_changed_locked"): eligibility,
    key(_H + "admission_cohorts", "seal_locked"): seal,
}
DATABASE_CASES = set(CASES)
