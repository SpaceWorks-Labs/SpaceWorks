"""Published results retain their frozen scores export after judge access lapses."""

import pytest

from apps.events.judging import exports
from apps.events.judging.projections import round_calculation
from apps.events.judging.results_workflow import publish
from tests.census.adapters.d02_judging_world import judging
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.fixtures_census_D02 import replay_world  # noqa: F401


@pytest.mark.django_db(transaction=True)
def test_scores_export_preserves_reviews_after_results_are_published(replay_world):
    world = replay_world
    judging(world, finalized=True, published=False)
    event = world.objects["event"]
    result = world.objects["result"]
    round_ = world.objects["judging_round"]
    rows_before = list(exports.scores_rows(event, names_visible=False))
    assert len(rows_before) >= 1
    assert rows_before[0]["reviews"] == 3

    publish(event.pk, actor=world.actor, data=envelope(result.version, result_revision_id=result.pk))

    assert list(exports.scores_rows(event, names_visible=False)) == rows_before
    assert not any(row["n"] > 0 for row in round_calculation(round_)["rows"])
