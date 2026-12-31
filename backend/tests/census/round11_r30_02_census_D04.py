"""Round 30 shard 02 (decisions 627, 760, 1012): hackathon submission integrity jobs on a persisted New York world, real function bodies.

Only the GitHub lookup (``_evidence``) and the programme preflight are doubles; the check rows, snapshots, stages, features and the write boundary are real.

* ``integrity_jobs.enqueue_checks``          a snapshot is queued once kickoff ``<= now`` (kickoff = ``submission_opens_at`` else the event start): one microsecond early queues nothing
* ``integrity_jobs.run_check``               a pending check runs from ``next_attempt_at <= now``; a provider outage retries at EXACTLY ``now + 1 hour`` elapsed
* ``integrity_jobs.sweep_space``             a due check (``next_attempt_at <= now``) is processed, one microsecond early is not
* ``stage_integrity.due_checks``             the push signal is due strictly AFTER ``(stage.deadline or event.ends_at) + grace`` (the cutoff instant itself is not)
* ``stage_integrity.sweep_after_deadline``   same strict cutoff; a done check is stamped ``after_deadline_state`` once
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
GRACE = timedelta(minutes=30)
_S = "events.submissions."


def _world(case, patch):
    """Hackathon on the scenario clock: one team, one snapshot frozen into stage 1 (deadline = scenario end, 30 min grace)."""
    from django.db import transaction
    from apps.events.hackathons.admission_models import HackathonApplication, HackathonConfig
    from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
    from apps.events.models import Event
    from apps.events.submissions.models_projects import HackathonSubmission, SubmissionSnapshot
    from apps.events.submissions.models_stages import SnapshotStage, SubmissionStage
    from apps.makerspaces.models import Makerspace
    from tests.events.ticketing_helpers import account, event_space, open_event
    from tests.l2_local.helpers import on
    end = case.bounds[1]
    space = event_space("r30-" + uuid4().hex[:10])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    on(space, "events.hackathons", "events.submission_integrity")
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(starts_at=end - 5 * DAY, ends_at=end + 30 * DAY)
    event.refresh_from_db()
    config = HackathonConfig.objects.create(event=event, enabled=True)
    user = account("r30-" + uuid4().hex[:10])
    with transaction.atomic():
        application = HackathonApplication.objects.create(event=event, member=user)
        team = HackathonTeam.objects.create(event=event, leader=user, name="Makers", normalized_name="makers")
        HackathonTeamMember.objects.create(event=event, team=team, member=user, application=application, creator=user, state="active")
        submission = HackathonSubmission.objects.create(event=event, team=team, state="submitted")
        snapshot = SubmissionSnapshot.objects.create(submission=submission, sequence=1, submitted_by=user, project={"title": "Robot"}, content_sha256="a" * 64)
        HackathonSubmission.objects.filter(pk=submission.pk).update(current_snapshot=snapshot)
    stage = SubmissionStage.objects.create(event=event, position=1, name="Stage 1", deadline=end, grace_minutes=30)
    SnapshotStage.objects.create(snapshot=snapshot, stage=stage)
    return type("W", (), {"space": space, "event": event, "config": config, "snapshot": snapshot, "stage": stage, "end": end})


def _check(w, at, **values):
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    SubmissionIntegrityCheck.objects.filter(snapshot=w.snapshot).delete()
    return SubmissionIntegrityCheck.objects.create(snapshot=w.snapshot, event=w.event, makerspace=w.space, next_attempt_at=at, **values)


def enqueue(case, patch):
    from apps.events.models import Event
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from apps.events.submissions import integrity_jobs
    w = _world(case, patch)
    for opens in (w.end, None):  # kickoff from the config, then the event start fallback
        type(w.config).objects.filter(pk=w.config.pk).update(submission_opens_at=opens)
        Event.objects.filter(pk=w.event.pk).update(starts_at=(w.end - 5 * DAY) if opens else w.end)
        for at, queued in ((w.end - EDGE, 0), (w.end, 1)):
            SubmissionIntegrityCheck.objects.filter(snapshot=w.snapshot).delete()
            freeze(patch, at)
            assert integrity_jobs.enqueue_checks(w.space, at) == queued, (case.name, opens, at)
            made = list(SubmissionIntegrityCheck.objects.filter(snapshot=w.snapshot))
            assert len(made) == queued and all(row.next_attempt_at == at for row in made), (case.name, opens, at)


def run_check(case, patch):
    from apps.events.submissions import integrity_jobs
    from apps.events.submissions.boundary_runtime import ProgrammeBoundary
    from apps.events.submissions.errors import SubmissionError
    w = _world(case, patch)
    patch.setattr(ProgrammeBoundary, "preflight", lambda self, **kwargs: None)
    patch.setattr(integrity_jobs, "_evidence", lambda snapshot, event: ("clear", None))
    for at, ran in ((w.end - EDGE, False), (w.end, True)):
        freeze(patch, at)
        check = _check(w, w.end)
        got = integrity_jobs.run_check(check, at)
        check.refresh_from_db()
        assert (got, check.state, check.attempts, check.checked_at) == (("clear", "clear", 1, at) if ran else ("pending", "pending", 0, None)), (case.name, at)

    def outage(snapshot, event):
        raise SubmissionError("integrity_provider_unavailable", 503)
    patch.setattr(integrity_jobs, "_evidence", outage)
    freeze(patch, w.end)
    check = _check(w, w.end)
    assert integrity_jobs.run_check(check, w.end) == "pending"
    check.refresh_from_db()
    assert (check.attempts, check.next_attempt_at, check.checked_at) == (1, w.end + HOUR, w.end), case.name


def sweep(case, patch):
    from apps.events.submissions import integrity_jobs
    from apps.events.submissions.boundary_runtime import ProgrammeBoundary
    w = _world(case, patch)
    patch.setattr(ProgrammeBoundary, "preflight", lambda self, **kwargs: None)
    patch.setattr(integrity_jobs, "_evidence", lambda snapshot, event: ("clear", None))
    for at, done, state in ((w.end - EDGE, 0, "pending"), (w.end, 1, "clear")):
        freeze(patch, at)
        check = _check(w, w.end)
        assert integrity_jobs.sweep_space(w.space, at) == done, (case.name, at)
        check.refresh_from_db()
        assert check.state == state, (case.name, at)


def due(case, patch):
    from apps.events.models import Event
    from apps.events.submissions import stage_integrity
    w = _world(case, patch)
    row = _check(w, w.end, state="clear")
    cutoff = w.end + GRACE
    for deadline, anchor in ((w.end, w.end), (None, None)):
        type(w.stage).objects.filter(pk=w.stage.pk).update(deadline=deadline)
        if deadline is None:  # no stage deadline: the event end plus grace is the cutoff
            Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)
        for at, picked in ((cutoff - EDGE, False), (cutoff, False), (cutoff + EDGE, True)):
            got = stage_integrity.due_checks(w.space, at)
            assert [(r.pk, c) for r, c in got] == ([(row.pk, cutoff)] if picked else []), (case.name, anchor, at)


def sweep_after(case, patch):
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from apps.events.submissions import stage_integrity
    w = _world(case, patch)
    cutoff = w.end + GRACE
    for at, done, state in ((cutoff - EDGE, 0, ""), (cutoff, 0, ""), (cutoff + EDGE, 1, "no_repository")):
        freeze(patch, at)
        row = _check(w, w.end, state="clear")
        assert stage_integrity.sweep_after_deadline(w.space, at) == done, (case.name, at)
        assert SubmissionIntegrityCheck.objects.get(pk=row.pk).after_deadline_state == state, (case.name, at)
    assert stage_integrity.sweep_after_deadline(w.space, cutoff + EDGE) == 0  # stamped once, never again


CASES = {
    key(_S + "integrity_jobs", "enqueue_checks"): enqueue,
    key(_S + "integrity_jobs", "run_check"): run_check,
    key(_S + "integrity_jobs", "sweep_space"): sweep,
    key(_S + "stage_integrity", "due_checks"): due,
    key(_S + "stage_integrity", "sweep_after_deadline"): sweep_after,
}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/submissions/integrity_jobs.py::enqueue_checks",  # a caller: it takes `now`
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
