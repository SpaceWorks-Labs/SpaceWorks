from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.events.judging import results_workflow as workflow
from apps.events.judging.models_results import EventResultRevision


@pytest.mark.parametrize("already_announced", [False, True])
def test_only_first_announcement_sets_retention_anchor(monkeypatch, already_announced):
    event = SimpleNamespace(pk=42)
    actor = SimpleNamespace(pk=17)
    locks = object()
    result = SimpleNamespace(pk=101, version=2, awards=Mock(), rounds=Mock())
    result.awards.all.return_value = []
    result.awards.select_related.return_value = []  # prize-lineage recovery reads the awards with their prizes
    result.rounds.select_related.return_value.all.return_value = []
    earlier = SimpleNamespace(pk=1, published_at=timezone.now()) if already_announced else None
    model = Mock()
    model.objects.filter.return_value.first.return_value = result
    model.objects.filter.return_value.order_by.return_value.first.return_value = result
    announcements = Mock()
    announcements.objects.filter.return_value.first.return_value = None
    announcements.objects.filter.return_value.order_by.return_value.first.return_value = earlier
    announcements.objects.create.return_value = SimpleNamespace(pk=2)
    state = SimpleNamespace(version=1, current_announcement_id=None, save=Mock())
    state_model = Mock()
    state_model.objects.get_or_create.return_value = (state, True)
    @contextmanager
    def mutation(*args, **kwargs):
        yield event, locks
    ports = Mock()
    monkeypatch.setattr(workflow, "mutation", mutation)
    monkeypatch.setattr(workflow, "command", lambda *args, run, **kwargs: run())
    monkeypatch.setattr(workflow, "EventResultRevision", model)
    monkeypatch.setattr(workflow, "ResultAnnouncement", announcements)
    monkeypatch.setattr(workflow, "ResultPublicationState", state_model)
    monkeypatch.setattr(workflow, "runtime", lambda: ports)
    monkeypatch.setattr(workflow, "audit", Mock())
    monkeypatch.setattr(workflow, "notice", Mock())
    monkeypatch.setattr("apps.events.judging.options.options_for", lambda event_id: None)  # no DB in this unit test
    recoveries = Mock()
    monkeypatch.setattr("apps.events.judging.prize_lineage.recoveries_for_correction_locked", recoveries)
    response = workflow.publish(42, actor=actor, data={"operation_id": str(uuid4()),
        "expected_version": 2, "result_revision_id": 101})
    assert response["state"] == "published"
    assert ports.publish_retention_locked.call_count == (0 if already_announced else 1)
    assert state.current_announcement.pk == 2
    recoveries.assert_called_once()  # a publish that moves the public pointer checks paid prizes for recovery


def test_result_snapshot_cannot_be_modified_through_model_save():
    result = EventResultRevision(event_id=42, version=1, algorithm_version="spaceworks-judging-v1",
                                 aggregates={}, content_sha256="a" * 64, finalized_at=timezone.now())
    result._state.adding = False
    result.aggregates = {"tampered": True}
    with pytest.raises(RuntimeError, match="append-only"):
        result.save()


def test_invalidating_one_ranked_view_invalidates_its_whole_ballot_exposure(monkeypatch):
    from apps.events.judging import ballot_invalidation
    assignment = SimpleNamespace(pk=81, round_id=2, judge_role_assignment_id=9, batch="v3")
    peer = SimpleNamespace(pk=82, state="scored", version=4, save=Mock())
    ballots = Mock()
    ballots.objects.filter.return_value.exists.return_value = True
    rows = Mock()
    rows.objects.select_for_update.return_value.filter.return_value.exclude.return_value.order_by.return_value = [peer]
    monkeypatch.setattr(ballot_invalidation, "JudgeRankingBallot", ballots)
    monkeypatch.setattr(ballot_invalidation, "JudgeAssignment", rows)
    monkeypatch.setattr(ballot_invalidation, "audit", Mock())
    monkeypatch.setattr(ballot_invalidation, "assert_locked", Mock())
    notification = Mock()
    monkeypatch.setattr(ballot_invalidation, "notice", notification)
    assert ballot_invalidation.invalidate_peers_locked(event=object(), actor=object(), assignment=assignment, locks=object()) == 1
    assert peer.state == "invalidated" and peer.version == 5
    assert notification.call_args.args[1:] == ("assignment_invalidated", 82, 5)


def _correction_world(monkeypatch, *, had_awards):
    event, previous = SimpleNamespace(pk=42, makerspace_id=1), SimpleNamespace(pk=7, version=3, awards=Mock())
    previous.awards.exists.return_value = had_awards
    model = Mock()
    model.objects.filter.return_value.order_by.return_value.first.return_value = previous

    @contextmanager
    def mutation(*args, **kwargs):
        yield event, object()
    monkeypatch.setattr(workflow, "mutation", mutation)
    monkeypatch.setattr(workflow, "command", lambda *args, run, **kwargs: run())
    monkeypatch.setattr(workflow, "EventResultRevision", model)
    passed = RuntimeError("past the award check")
    monkeypatch.setattr(workflow, "JudgingRound", Mock(objects=Mock(select_for_update=Mock(side_effect=passed))))


def _correct(**fields):
    return workflow.finalize(42, actor=SimpleNamespace(pk=17), correction=True, data={"operation_id": str(uuid4()),
        "expected_version": 3, "round_ids": [5], "integrity_reviewed": True, "reason": "Typo", **fields})


def test_a_correction_never_takes_away_every_award_unasked(monkeypatch):
    from rest_framework.exceptions import ValidationError
    _correction_world(monkeypatch, had_awards=True)
    with pytest.raises(ValidationError) as refused:
        _correct(awards=[])
    assert "awards" in refused.value.detail
    with pytest.raises(RuntimeError, match="past the award check"):
        _correct(awards=[], no_awards=True)


def test_a_correction_of_a_result_without_awards_needs_no_statement(monkeypatch):
    _correction_world(monkeypatch, had_awards=False)
    with pytest.raises(RuntimeError, match="past the award check"):
        _correct(awards=[])


def test_titles_are_for_the_screen_and_never_enter_the_frozen_calculation(monkeypatch):
    from apps.events.judging import projections
    calculation = {"algorithm_version": "v1", "rows": [{"snapshot_id": 418, "n": 3}], "coverage_complete": True}
    monkeypatch.setattr(projections, "_calculate", lambda round: (calculation, {418: SimpleNamespace(title="Solar Kettle")}))
    assert projections.titled_calculation(object())["rows"] == [{"snapshot_id": 418, "n": 3, "title": "Solar Kettle"}]
    assert "title" not in projections.round_calculation(object())["rows"][0]


def _choose(monkeypatch, *, event_id=42, current=True, eligible=True, scored=True):
    prize = SimpleNamespace(pk=3, name="Best hack", track_id=None, award_count=2)
    monkeypatch.setattr(workflow, "HackathonPrize", SimpleNamespace(objects=SimpleNamespace(filter=lambda **_kw: [prize])))
    snapshot = SimpleNamespace(id=9, event_id=event_id, current=current, eligible=eligible, prize_ids=(3,), track_ids=())
    monkeypatch.setattr(workflow, "runtime", lambda: SimpleNamespace(snapshot=lambda _pk: snapshot))
    calculations = [{"rows": [{"snapshot_id": 9, "n": 1 if scored else 0, "rank": 1}]}]
    return workflow._awards(SimpleNamespace(pk=42), [{"prize_id": 3, "snapshot_id": 9, "rank": 2, "public_requested": True}], calculations)


@pytest.mark.parametrize("state,words", [({"eligible": False}, "can no longer win"), ({"current": False}, "can no longer win"),
                                         ({"scored": False}, "has no scores")])
def test_a_winner_that_dropped_out_is_named_with_what_to_do(monkeypatch, state, words):
    """screens-03-r2 F3: a correction after a disqualification used to answer a bare 404."""
    with pytest.raises(ValidationError) as refused:
        _choose(monkeypatch, **state)
    message = str(refused.value.detail["awards"])
    assert "Best hack, rank 2" in message and words in message and "remove this award" in message


def test_a_project_of_another_event_stays_unknown(monkeypatch):
    with pytest.raises(Http404):
        _choose(monkeypatch, event_id=7, eligible=False)
