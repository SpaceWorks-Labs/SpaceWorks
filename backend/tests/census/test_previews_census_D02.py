"""Key-bearing previews must not silently accept a different canonical command (595.1)."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.judging.calculations import ALGORITHM_VERSION
from apps.events.judging.definitions_workflow import save_definition
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {
    "apps.events.hackathons.views_decisions.DecisionPreviewView:POST": ("admission",),
    "apps.events.mentoring.views_operations.AssignmentPreviewView:POST": ("mentoring",),
    "apps.events.judging.views_results.ResultsPreview:POST": ("judging",),
}


def _preview(world, kind, transport):
    event, application, team = (world.objects[key] for key in ("event", "application", "team"))
    if kind == "admission":
        name = "events-programme-admin-application-decisions-preview"
        values = envelope(event.version, decisions=[{"application_id": application.pk,
            "expected_version": application.version, "outcome": "offer", "reason_code": "reviewed"}])
        changes = {("decisions", 0, "outcome"): "reject"}
        expected = {"counts": {"offered": 0, "confirmed": 1, "offer_capacity": None,
            "offer_spots_left": None, "hard_spots_left": None},
            "selection": {"selected": [application.pk], "skipped": [], "offer_spots_left": None}}
    elif kind == "mentoring":
        name = "events-programme-admin-mentor-assignments-preview"
        values = envelope(event.version, team_ids=[team.pk], mode="round_robin")
        changes = {"mode": "skill_match", "skill_weights": {"woodwork": 2}}
        expected = {"assignments": [], "unsatisfied_team_ids": [team.pk]}
    else:
        name = "events-programme-admin-results-preview"
        rounds = [save_definition(event.pk, actor=world.actor, kind="judging-rounds",
            data=envelope(key="d02-preview-" + str(n), mode="top3"))["id"] for n in range(2)]
        values, changes = envelope(round_ids=[rounds[0]]), {"round_ids": [rounds[1]]}
        expected = {"event_id": event.pk, "algorithm_version": ALGORITHM_VERSION,
            "rounds": [{"id": rounds[0], "algorithm_version": ALGORITHM_VERSION,
                        "rows": [], "coverage_complete": False}]}
    command = request(world, reverse(name, kwargs={"pk": event.pk}), transport=transport, values=values)
    different = command.changed(changes)
    assert different.prepared.serializer.validated_data != command.prepared.serializer.validated_data
    first = command.send()
    assert (first.status_code, first.data) == (200, expected), first.data
    return command, different, first


@pytest.mark.parametrize("kind", ["admission", "mentoring", "judging"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_preview_identical_retry_has_the_exact_answer_and_no_additional_effect(replay_world, kind, transport):
    command, _different, first = _preview(replay_world, kind, transport)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-15: key-bearing previews ignore changed canonical command intent")
@pytest.mark.parametrize("kind", ["admission", "mentoring", "judging"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_preview_changed_intent_under_the_same_key_is_an_exact_conflict(replay_world, kind, transport):
    command, different, first = _preview(replay_world, kind, transport)
    assert first.status_code == 200
    before = command.effects()
    refused = different.send()
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)
