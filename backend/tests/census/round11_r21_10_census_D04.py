"""Round 21 shard 10 (decisions 627, 760, 898): mentor round commands and the team import on the r17 programme world (``round11_r17_world.help_world``), New York space.

* ``round_workflow.transition.mutate``  a round opens only inside ``opens_at <= now < closes_at`` (close EXCLUSIVE); closing ends every lease at the clock
* ``round_workflow.visit.mutate``       a claim is refused with ``round_closed`` at ``now >= closes_at``; the lease lasts ``min(now + 10 minutes, closes_at)`` (elapsed minutes)
* ``round_workflow.visit.authorize``    the team-eligibility check is asked about the exact clock (``at = now``)
* ``import_workflow.preview.mutate``    a preview expires ``15`` elapsed minutes after the clock; ``commit.mutate`` refuses it at ``expires_at <= now`` (the instant is already late)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r17_world_census_D04 import help_world, probes
from tests.census.round11_r21_08_census_D04 import _far, _windows
from tests.census.round11_r5_world_census_D04 import freeze

MIN = timedelta(minutes=1)


def _round(w, *, state, opens_at, closes_at, index=None):
    from apps.events.mentoring.models import MentorRound
    return fill(MentorRound, w.ctx, event=w.event, makerspace=w.space, index=index or MentorRound.objects.count() + 1,
                key="r21-" + uuid4().hex[:8], label="Census round", opens_at=opens_at, closes_at=closes_at, state=state)


def _close_live(w):
    from apps.events.mentoring.models import MentorRound
    MentorRound.objects.filter(event=w.event, state="live").update(state="closed")


def transition(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import round_workflow
    from apps.events.mentoring.models import MentorRoundLock
    w = help_world(case, patch)
    for field, refused in (("opens_at", (True, False, False)), ("closes_at", (False, True, True))):
        for at, closed in zip(probes(case)[1], refused, strict=True):
            _close_live(w)
            window = (w.end, w.end + 120 * MIN) if field == "opens_at" else (w.end - 120 * MIN, w.end)
            row = _round(w, state="draft", opens_at=window[0], closes_at=window[1])
            freeze(patch, at)
            payload = {"operation_id": uuid4(), "expected_version": row.version}
            try:
                round_workflow.transition(actor=w.adapter.issuer, event_id=w.event.pk, round_id=row.pk, payload=payload, action="open")
                got = False
            except ProgrammeError as error:
                assert error.detail["code"] == "round_closed", (case.name, field, at, error.detail)
                got = True
            assert got is closed, (case.name, field, at)
    for at in probes(case)[1]:  # closing ends every lease AT the clock (never later, never the UTC day)
        _close_live(w)
        row = _round(w, state="live", opens_at=at - 600 * MIN, closes_at=at + 600 * MIN)
        lease = fill(MentorRoundLock, w.ctx, event=w.event, makerspace=w.space, team=w.team, round=row, mentor=w.roles[0], lease_uuid=uuid4(),
                     generation=1, expires_at=at + 60 * MIN, heartbeat_at=at, started_at=at)
        freeze(patch, at)
        round_workflow.transition(actor=w.adapter.issuer, event_id=w.event.pk, round_id=row.pk,
                                  payload={"operation_id": uuid4(), "expected_version": row.version}, action="close")
        lease.refresh_from_db()
        row.refresh_from_db()
        assert (row.state, lease.expires_at) == ("closed", at), (case.name, at, row.state, lease.expires_at)


def _claim(w, patch, at, round_row):
    from apps.events.mentoring import round_workflow
    freeze(patch, at)
    payload = {"operation_id": uuid4(), "expected_version": round_row.version}
    return round_workflow.visit(actor=w.mentors[0], event_id=w.event.pk, round_id=round_row.pk, team_id=w.team.pk, payload=payload, action="claim")


def visit(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring.models import MentorRoundLock
    w = help_world(case, patch)
    _windows(w, _far(w), _far(w))
    for at, closed in zip(probes(case)[1], (False, True, True), strict=True):  # the round closes AT ``end``
        _close_live(w)
        row = _round(w, state="live", opens_at=w.end - 600 * MIN, closes_at=w.end)
        try:
            _claim(w, patch, at, row)
            got = False
        except ProgrammeError as error:
            assert error.detail["code"] == "round_closed", (case.name, at, error.detail)
            got = True
        assert got is closed, (case.name, at)
    for at in probes(case)[1]:  # the lease is capped by the round close: now + 10 min, or the close instant
        for closes_at, expected in ((at + 600 * MIN, at + 10 * MIN), (at + 4 * MIN, at + 4 * MIN)):
            _close_live(w)
            row = _round(w, state="live", opens_at=at - 600 * MIN, closes_at=closes_at)
            _claim(w, patch, at, row)
            assert MentorRoundLock.objects.get(round=row, team=w.team).expires_at == expected, (case.name, at, closes_at)


def visit_authorize(case, patch):
    w = help_world(case, patch)
    _windows(w, _far(w), _far(w))
    asked = []
    teams = w.adapter.teams
    original = teams.require_eligible
    patch.setattr(teams, "require_eligible", lambda **values: (asked.append(values["at"]), original(**values))[1], raising=False)
    for at in probes(case)[1]:
        _close_live(w)
        row = _round(w, state="live", opens_at=at - 600 * MIN, closes_at=at + 600 * MIN)
        _claim(w, patch, at, row)
        assert asked[0] == at, (case.name, at, asked)
        asked.clear()


def _import_port(w, patch):
    teams = w.adapter.teams
    patch.setattr(teams, "validate_import", lambda **values: values["rows"], raising=False)
    patch.setattr(teams, "import_locked", lambda **values: None, raising=False)


def preview(case, patch):
    from apps.events.mentoring import import_workflow
    w = help_world(case, patch)
    _import_port(w, patch)
    for at in probes(case)[1]:
        freeze(patch, at)
        row = import_workflow.preview(actor=w.adapter.issuer, event_id=w.event.pk,
                                      payload={"operation_id": uuid4(), "expected_version": 0, "rows": [{"team_id": w.team.pk}]}).row
        assert row.expires_at == at + 15 * MIN, (case.name, at, row.expires_at)


def commit(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import import_workflow
    w = help_world(case, patch)
    _import_port(w, patch)
    end = probes(case)[0]
    for at, expired in zip(probes(case)[1], (False, True, True), strict=True):
        freeze(patch, end - 15 * MIN)  # the preview is made so that it expires AT ``end``
        made = import_workflow.preview(actor=w.adapter.issuer, event_id=w.event.pk,
                                       payload={"operation_id": uuid4(), "expected_version": 0, "rows": [{"team_id": w.team.pk}]}).row
        assert made.expires_at == end, (case.name, made.expires_at)
        freeze(patch, at)
        payload = {"operation_id": uuid4(), "expected_version": made.version, "preview_token": made.token, "mapping_sha256": made.mapping_sha256}
        try:
            import_workflow.commit(actor=w.adapter.issuer, event_id=w.event.pk, payload=payload)
            got = False
        except ProgrammeError as error:
            assert error.detail["code"] == "preview_expired", (case.name, at, error.detail)
            got = True
        assert got is expired, (case.name, at)


_O = "apps/events/mentoring/"
CASES = {
    _O + "round_workflow.py::transition.mutate": transition,
    _O + "round_workflow.py::visit.mutate": visit,
    _O + "round_workflow.py::visit.authorize": visit_authorize,
    _O + "import_workflow.py::preview.mutate": preview,
    _O + "import_workflow.py::commit.mutate": commit,
}
DATABASE_CASES = set(CASES)
