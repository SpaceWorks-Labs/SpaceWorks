"""Round 23 shard 06 (decisions 627, 760): judging rounds on the CX world (``round11_r23_world_cx.cx_world``), New York space, real commands.

* ``round_workflow._open``                  a draft round opens only inside ``[opens_at, closes_at)``: ``now < opens_at`` and ``now >= closes_at`` both refuse
* ``progress.next_project.run``             "score next" works while ``now < closes_at`` (refused at the closing instant)
* ``views_scoring.assignment_projection``   ``score`` / ``recuse`` stay offered only while ``now < closes_at``
* ``progress.report``                       a draft is stale when ``saved_at < now - 24 h`` (strict: exactly 24 h old is still fresh)
* ``deposits.settle.run``                   deposits settle only once the event has ended (``ends_at > now`` refuses; ``ends_at == now`` settles)
"""
from decimal import Decimal
from uuid import uuid4

from tests.census.round11_r23_world_cx_census_D04 import cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

_J = "events.judging."


def _cmd(version=0, **values):
    return {"operation_id": str(uuid4()), "expected_version": version, **values}


def _refused(error, *codes):
    detail = getattr(error, "detail", None)
    return isinstance(detail, dict) and (not codes or detail.get("code") in codes)


def open_round(scenario, patch):
    from apps.events.judging.errors import ProgrammeError
    from apps.events.judging.models_definitions import JudgingRound
    from apps.events.judging.round_workflow import transition
    with cx_world(scenario, patch) as w:
        for field, expected in (("opens_at", (True, False, False)), ("closes_at", (False, True, True))):
            for at, refused_expected in zip(probes(scenario)[1], expected, strict=True):
                round_ = JudgingRound.objects.create(event=w.event, key="r23-" + uuid4().hex[:8], mode="top3", **{field: w.end})
                freeze(patch, at)
                try:
                    transition(w.event.pk, round_.pk, actor=w.actor, action="open", data=_cmd(round_.version))
                    refused = False
                except ProgrammeError:
                    refused = True
                assert refused is refused_expected, (scenario.name, field, at)
                round_.refresh_from_db()
                assert round_.state == ("draft" if refused else "open"), (scenario.name, field, at, round_.state)


def next_project(scenario, patch):
    from apps.events.judging.errors import ProgrammeError
    from apps.events.judging.progress import next_project as command
    from tests.events.judging_world_cx11a_a2 import assignment, open_round as open_weighted
    with cx_world(scenario, patch) as w:
        w.rows["round"].closes_at = w.end  # an opened round is frozen: the window is set in the same save that opens it
        round_ = open_weighted(w.rows)
        assignment(w.rows, round_, w.judge)
        for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
            freeze(patch, at)
            try:
                got = command(w.event.pk, round_.pk, actor=w.actor, data=_cmd())
                refused = False
            except ProgrammeError:
                refused = True
            assert refused is closed, (scenario.name, at)
            if not refused:
                assert got["assignment_id"] is not None, (scenario.name, at, got)


def assignment_projection(scenario, patch):
    from apps.events.judging.views_scoring import assignment_projection as project
    from tests.events.judging_world_cx11a_a2 import assignment, open_round as open_weighted
    with cx_world(scenario, patch) as w:
        w.rows["round"].closes_at = w.end
        round_ = open_weighted(w.rows)
        row = assignment(w.rows, round_, w.judge)
        for at, open_ in zip(probes(scenario)[1], (True, False, False), strict=True):
            freeze(patch, at)
            actions = project(w.actor, type(row).objects.get(pk=row.pk), w.event)["allowed_actions"]
            assert actions == (["score", "recuse", "skip"] if open_ else []), (scenario.name, at, actions)


def report(scenario, patch):
    from apps.events.judging.models_scoring import JudgeScore
    from apps.events.judging.progress import STALE_AFTER, report as build
    from tests.events.admitted_setup_r41_cx11a import admitted
    from tests.events.judging_world_cx11a_a2 import assignment, open_round as open_weighted
    with cx_world(scenario, patch, plain=True) as w:
        round_ = open_weighted(w.rows)
        row = assignment(w.rows, round_, w.judge)
        JudgeScore.objects.create(assignment=row, event=w.event, makerspace_id=w.space.pk, saved_at=w.end - STALE_AFTER)
        for at, stale in zip(probes(scenario)[1], (False, False, True), strict=True):
            freeze(patch, at)
            with admitted(w.event, w.actor, command="judging.progress.next_project", permission="judge"):  # a live events admission for the private reads
                got = build(w.event.pk, round_.pk, actor=w.actor)["stale_drafts"]
            assert bool(got) is stale, (scenario.name, at, got)
            assert not stale or got[0]["assignment_id"] == row.pk


def settle(scenario, patch):
    from apps.events.judging.deposits import settle as command
    from apps.events.judging.errors import ProgrammeError
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from apps.events.models import Event
    with cx_world(scenario, patch) as w:
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)
        for at, early in zip(probes(scenario)[1], (True, False, False), strict=True):
            options, _ = HackathonProgrammeOptions.objects.get_or_create(event=w.event)
            HackathonProgrammeOptions.objects.filter(pk=options.pk).update(deposit_amount=Decimal("100"), deposits_settled_at=None)
            options.refresh_from_db()
            freeze(patch, at)
            try:
                command(w.event.pk, actor=w.actor, data=_cmd(options.version))
                refused = False
            except ProgrammeError as error:
                assert _refused(error, "event_not_ended"), (scenario.name, at, error.detail)
                refused = True
            assert refused is early, (scenario.name, at)
            options.refresh_from_db()
            assert (options.deposits_settled_at is None) is early, (scenario.name, at)
            if not early:
                assert options.deposits_settled_at == at, (scenario.name, at)


CASES = {
    key(_J + "round_workflow", "_open"): open_round,
    key(_J + "progress", "next_project.run"): next_project,
    key(_J + "views_scoring", "assignment_projection"): assignment_projection,
    key(_J + "progress", "report"): report,
    key(_J + "deposits", "settle.run"): settle,
}
DATABASE_CASES = set(CASES)
