"""Round 28 shard 09 (decisions 627, 760): hackathon submission stages on ``tests/submit_content_local/stage_helpers.world`` (real stages / teams / projects, the suite's own authorized fake boundary), New York space.

A stage window is ``now <= deadline + grace`` (INCLUSIVE at the cutoff); after it the stage is closed (late policy ``reject``) or flagged late (``accept_flagged``).

* ``workflow.command`` / ``stage_submit.resolve``  a submit is accepted up to and AT the cutoff (``submission_deadline`` 409 one microsecond later); ``accept_flagged`` freezes a LATE entry
* ``stage_submit.check_draft`` / ``check_upload``   content the active stage does not take is refused only while a stage is active (nothing is refused once every stage is closed)
* ``stage_projection.participant_stages``           ``status`` is ``open`` through the cutoff, ``closed`` after; ``effective_deadline`` follows a team extension
* ``stage_staff.extend``                            an extension may not pass the event end (``until > ends_at`` refused, exactly the end accepted)
* ``stage_notices.reminder_recipients``             the reminder audience is empty strictly after the deadline (the deadline instant itself still reminds)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.events.admitted_setup_r41_cx11a import admitted
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
_S = "events.submissions."


def _w(case, patch, *, teams=3, **stage_values):
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.submit_content_local.stage_helpers import stage, world
    w = world(patch, teams=teams)
    end = case.bounds[1]
    Makerspace.objects.filter(pk=w.event.makerspace_id).update(timezone="America/New_York")
    Event.objects.filter(pk=w.event.pk).update(starts_at=end - 5 * DAY, ends_at=end + 30 * DAY)
    w.event.refresh_from_db()
    w.end, w.stage = end, stage(w.event, deadline=end, **stage_values)
    return w


def _context(w, index=0):
    from apps.events.submissions.ports import SubmissionContext
    return SubmissionContext(event=w.event, team_id=w.teams[index].team.pk, member_ids=(), leader_id=None, deadline=w.event.ends_at, late_policy="reject")


def _code(call):
    from apps.events.submissions.errors import SubmissionError
    try:
        call()
    except SubmissionError as error:
        return error.detail["code"]
    return "ok"


def command(invoke, case, patch):
    from apps.events.submissions.models_stages import SubmissionStageEntry
    from tests.submit_content_local.stage_helpers import REPO, run, save
    for policy, wanted in (("reject", ("ok", "ok", "submission_deadline")), ("accept_flagged", ("ok", "ok", "ok"))):
        w = _w(case, patch, late_policy=policy)
        for index, (at, want) in enumerate(zip((w.end - EDGE, w.end, w.end + EDGE), wanted, strict=True)):
            freeze(patch, w.end - 2 * DAY)
            with admitted(w.event, w.teams[index].user, command="submissions.boundary_runtime.locked", revalidate=lambda fresh: None):
                version = save(w, links=[REPO], team=index)["version"]
            freeze(patch, at)
            result = []
            with admitted(w.event, w.teams[index].user, command="submissions.boundary_runtime.locked", revalidate=lambda fresh: None):
                got = _code(lambda: result.append(run(w, "submit", version, team=index)))
            assert got == want, (case.name, policy, at, got)
            if got == "ok":
                entry = SubmissionStageEntry.objects.get(stage=w.stage, submission__team_id=w.teams[index].team.pk)
                assert entry.current_snapshot_id == result[0]["snapshot_id"], (case.name, at)


def resolve(invoke, case, patch):
    for policy, wanted in (("reject", ("ok", "ok", "submission_deadline")), ("accept_flagged", ("ok", "ok", "ok"))):
        w = _w(case, patch, teams=1, late_policy=policy)
        for at, want in zip((w.end - EDGE, w.end, w.end + EDGE), wanted, strict=True):
            got = _code(lambda: invoke(None, _context(w), {}, at, "submit"))
            assert got == want, (case.name, policy, at, got)
            if want == "ok":
                stage, late, extension = invoke(None, _context(w), {}, at, "submit")
                assert stage.pk == w.stage.pk and late is (at > w.end) and extension is None, (case.name, policy, at)


def check_draft(invoke, case, patch):
    w = _w(case, patch, teams=1, content_mode="files_only")
    for at, refused in zip((w.end - EDGE, w.end, w.end + EDGE), (True, True, False), strict=True):
        got = _code(lambda: invoke(None, _context(w), {"links": [{"kind": "repo", "url": "https://github.com/example/p"}]}, now=at))
        assert got == ("submission_links_disabled" if refused else "ok"), (case.name, at, got)


def check_upload(invoke, case, patch):
    w = _w(case, patch, teams=1, content_mode="links_only")
    for at, refused in zip((w.end - EDGE, w.end, w.end + EDGE), (True, True, False), strict=True):
        freeze(patch, at)
        got = _code(lambda: invoke(None, _context(w), "image", 10))
        assert got == ("submission_files_disabled" if refused else "ok"), (case.name, at, got)


def participant_stages(invoke, case, patch):
    from apps.events.submissions.models_stages import StageExtension
    w = _w(case, patch, teams=1)
    team = w.teams[0].team
    for at, status in zip((w.end - EDGE, w.end, w.end + EDGE), ("open", "open", "closed"), strict=True):
        rows, active = invoke(w.event, None, team.pk, now=at)
        assert (rows[0]["status"], rows[0]["effective_deadline"], rows[0]["extended"]) == (status, w.end, False), (case.name, at)
        assert (active == w.stage.pk) is (status == "open"), (case.name, at)
    StageExtension.objects.create(stage=w.stage, team=team, until=w.end + DAY, reason="census", created_by=w.teams[0].user)
    rows, active = invoke(w.event, None, team.pk, now=w.end + EDGE)
    assert (rows[0]["status"], rows[0]["effective_deadline"], rows[0]["extended"], active) == ("open", w.end + DAY, True, w.stage.pk), case.name


def extend(invoke, case, patch):
    from apps.events.models import Event
    w = _w(case, patch, teams=1)
    Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)
    for until, want in ((w.end, "ok"), (w.end + EDGE, "invalid_extension")):
        values = {"team_id": w.teams[0].team.pk, "until": until, "reason": "census", "operation_id": uuid4()}
        assert _code(lambda: invoke(actor=w.teams[0].user, event_id=w.event.pk, stage_id=w.stage.pk, values=values)) == want, (case.name, until)


def reminders(invoke, case, patch):
    from apps.events.submissions.stage_notices import reminder_revision
    patch.setattr("apps.events.judging.options.option", lambda event, name: True)
    w = _w(case, patch, teams=1)
    row = NS(source_id=w.stage.pk, event_id=w.event.pk, event=w.event, revision=reminder_revision(w.stage))
    for at, audience in zip((w.end - EDGE, w.end, w.end + EDGE), (1, 1, 0), strict=True):
        freeze(patch, at)
        assert len(invoke(row)) == audience, (case.name, at)


def _k(module, name):
    return key(_S + module, name)


_ROWS = (("workflow", "command", command), ("stage_submit", "resolve", resolve), ("stage_submit", "check_draft", check_draft), ("stage_submit", "check_upload", check_upload),
         ("stage_projection", "participant_stages", participant_stages), ("stage_staff", "extend", extend), ("stage_notices", "reminder_recipients", reminders))
CASES = {_k(m, n): callable_case(_k(m, n), fn) for m, n, fn in _ROWS}
DATABASE_CASES = set(CASES)
