"""Audited disclosure preserves all rows except the exact per-release audit (595.2)."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.judging import prize_claims
from apps.events.judging.models_prize_money import HackathonPrizeClaim
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_judging_world import judging
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.judging.views_prize.PrizeClaimReveal:POST": ("same", "changed")}


def _reveal(world, settings):
    judging(world)
    event, award = world.objects["event"], world.objects["award"]
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(world.space.pk): {
        "templates": [["US", "cash", "cash", 1]], "routing_documents": []}}
    prize_claims.submit(event.pk, award.pk, actor=world.actor, data=envelope(
        country="US", method="cash", details={"holder_name": "D02 winner"}))
    claim = HackathonPrizeClaim.objects.get(event=event, share__award=award)
    command = request(world, reverse("events-programme-admin-prize-claim-reveal", kwargs={
        "pk": event.pk, "share_id": claim.share_id}), values=envelope(claim.version, reason_code="pay_winner"))
    different = command.changed({"reason_code": "verify_details"})
    first = command.send()
    assert (first.status_code, first.data) == (200, {"share_id": claim.share_id, "country": "US", "method": "cash",
        "details": {"holder_name": "D02 winner"}, "pan": ""}), first.data
    return command, different, first, claim


def test_prize_reveal_retry_preserves_the_answer_with_one_exact_disclosure_audit(replay_world, settings):
    command, _different, first, claim = _reveal(replay_world, settings)
    before = command.effects()
    audits = {row["id"]: row for row in AuditLog.objects.values()}
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    after = command.effects()
    current = {row["id"]: row for row in AuditLog.objects.values()}
    assert {pk: current[pk] for pk in audits} == audits
    added = [row for pk, row in current.items() if pk not in audits]
    assert len(added) == 1
    row = added[0]
    assert (row["action"], row["actor_id"], row["makerspace_id"], row["target_type"], row["target_id"], row["meta"]) == (
        "event.prize.claim_revealed", replay_world.actor.pk, replay_world.space.pk,
        "events.hackathonprizeclaim", str(claim.pk), {"event_id": claim.event_id, "share_id": claim.share_id,
                                                    "reason_code": "pay_winner"})
    assert before.observed_at <= row["created_at"] <= after.observed_at
    # The complete audit table is proven row by row above, never discarded.
    assert after.keys() == before.keys()
    assert {key: value for key, value in after.items() if key != "audit.AuditLog"} == {
        key: value for key, value in before.items() if key != "audit.AuditLog"}
    assert after.callbacks == before.callbacks


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-17: prize disclosure ignores its operation key when the reason changes")
def test_prize_reveal_changed_reason_under_the_same_key_is_a_typed_conflict(replay_world, settings):
    command, different, first, _claim = _reveal(replay_world, settings)
    assert first.status_code == 200
    before = command.effects()
    refused = different.send()
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)
