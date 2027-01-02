"""A finalized round that lost reviews cannot take an exception any more: the refusal names the way out.

Disqualifying a project invalidates its assignments also in a finalized round, and reinstating leaves that
round as it was (``judging.reinstate``). A correction of the results then goes through a new round.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.judging.models_results import EventResultRevision, EventResultRound
from tests.hackmoney_local.helpers import command, world  # noqa: F401
from tests.hackmoney_local.prize_helpers import winning_award
from tests.l21b_local.test_finalists_and_rounds import assign_all, close_and_finalize, score_all, weighted_round
from tests.parity_0120.fix_hack.test_payout_flows_db import moderate, with_stage

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_reinstated_project_is_corrected_through_a_new_round(world, monkeypatch):
    award, _ = winning_award(world)
    project = with_stage(world, award)
    moderate(world, project, "triage", triage="ineligible")
    moderate(world, project, "reinstate")
    old = EventResultRound.objects.select_related("round").get(result=award.result).round
    client = APIClient()
    client.force_authenticate(world.manager)
    url = reverse("events-programme-admin-results-correct", args=[world.event.pk])

    def correct(round):
        body = command(
            award.result.version, round_ids=[round.pk], integrity_reviewed=True, reason="Reinstated",
            awards=[{"prize_id": award.prize_id, "snapshot_id": award.submission_snapshot_id, "rank": 1}])
        # The results screen repeats the command's operation id in this header.
        return client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=str(body["operation_id"]))

    refused = correct(old)
    assert refused.data["code"] == "incomplete_coverage", refused.data
    assert old.key in str(refused.data["detail"]) and "new round" in str(refused.data["detail"])
    assert EventResultRevision.objects.filter(event=world.event).count() == 1

    # The world's port is a table without stages: let it answer the stage's question with every project.
    monkeypatch.setattr(world.ports, "snapshots", lambda event_id, stage_id=None: tuple(
        row for row in world.ports.snaps.values() if row.event_id == event_id))
    new = weighted_round(world, "again")
    assign_all(world, new)
    score_all(world, new, dict(zip(world.snapshots, (5, 2))))
    close_and_finalize(world, new)
    accepted = correct(new)
    assert accepted.status_code in (200, 201), accepted.data
    old.refresh_from_db()
    assert old.state == "finalized" and old.coverage_exception_id is None  # the old round is as it was
