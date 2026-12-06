"""Published prize witnesses, encrypted claims and manual payout commands."""
import json
from datetime import timedelta
from decimal import Decimal

from tests.census.adapters.d02_family_i import DETAILS, _share_and_claim
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch16_judging import scoring_control
from tests.census.adapters.d07_sweep_batch16_programme import participant_team, programme
from tests.census.adapters.d07_sweep_batch17_judging import save_prize, submission_for


CHOICE_SETTINGS = ("peoples-choice", "PATCH")
CHOICE_LIST = ("peoples-choice-payouts", "GET")
CHOICE_PAY = ("peoples-choice-payouts", "POST")
REVEAL = ("prize-claim-reveal", "POST")
PAYOUT = ("prize-payouts", "POST")
REVERSE = ("prize-payouts-reverse", "POST")
SPLIT = ("prize-split", "POST")
CASES = {CHOICE_SETTINGS, CHOICE_LIST, CHOICE_PAY, REVEAL, PAYOUT, REVERSE, SPLIT}


def payout_fields():
    from django.utils import timezone

    return {"method": "bank_transfer", "reference": "D07 reviewed prize payment",
            "paid_on": timezone.localdate().isoformat(), "tds_amount": "0"}


def choice_control(case, world):
    # 1290 sweep: seed the frozen People's Choice result and payable winning standing from a real snapshot; backend/apps/events/judging/peoples_choice_results.py:79-90 and peoples_choice_payouts.py:29-79
    from django.utils import timezone
    from apps.events.judging import peoples_choice
    from apps.events.judging.models_peoples_choice import PeoplesChoiceResult, PeoplesChoiceStanding

    event, config = programme(world)
    bindings = {"pk": event.pk}
    if case == CHOICE_SETTINGS:
        return bindings, envelope(enabled=True), None, event
    team = participant_team(world, event, config)
    snapshot = submission_for(world, event, team).objects["snapshot"]
    prize = save_prize(world, event)
    now = timezone.now()
    peoples_choice.update(event.pk, actor=world.actor, data=envelope(
        enabled=True, prize_id=prize.pk, opens_at=(now - timedelta(hours=2)).isoformat(),
        closes_at=(now - timedelta(hours=1)).isoformat()))
    result = PeoplesChoiceResult.objects.create(event=event, prize=prize, prize_name=prize.name,
        total_votes=1, published_at=now, published_by=world.actor)
    standing = PeoplesChoiceStanding.objects.create(result=result, submission_snapshot=snapshot, votes=1, rank=1, winner=True)
    body = envelope(standing_id=standing.pk, **payout_fields()) if case == CHOICE_PAY else None
    return bindings, body, None, (standing, team.leader_id)


def award_control(case, world):
    # 1290 sweep: publish an award over a scored selection, then use its sealed winner as the split, claim or payout subject; backend/apps/events/judging/results_workflow.py:78-153 and prize_shares.py:52-77
    from apps.events.judging import payouts, prize_claims, results_workflow
    from apps.events.judging.models_payouts import HackathonPrizePayout
    from apps.events.judging.models_results import EventResultRevision

    event, config = programme(world)
    prize = save_prize(world, event)
    team = participant_team(world, event, config)
    project = submission_for(world, event, team, prize_ids=[prize.pk])
    snapshot = project.objects["snapshot"]
    round_ = scoring_control(case, world, world.actor, event, snapshot)
    result = results_workflow.finalize(event.pk, actor=world.actor, data=envelope(
        round_ids=[round_.pk], integrity_reviewed=True,
        awards=[{"prize_id": prize.pk, "snapshot_id": snapshot.pk, "rank": 1, "public_requested": False}]))
    results_workflow.publish(event.pk, actor=world.actor, data=envelope(result["version"], result_revision_id=result["id"]))
    award = EventResultRevision.objects.get(pk=result["id"]).awards.get(prize=prize)
    project.objects.update(judging_round=round_, award=award)
    bindings = {"pk": event.pk}
    if case == SPLIT:
        body = envelope(shares=[{"member_id": team.leader_id, "amount": str(prize.amount_per_winner)}])
        return {**bindings, "award_id": award.pk}, body, None, (award, team.leader_id)
    # 1290 sweep: use a retained encrypted claim and a verifier outside the role roster; backend/apps/events/judging/prize_claims.py:217-256 and payout_checks.py:34-48
    from apps.encryption.crypto import is_envelope

    share, claim = _share_and_claim(project, member=team.leader, tag="d07")
    details, pan = type(claim).objects.values_list("details", "pan").get(pk=claim.pk)
    assert is_envelope(details) and is_envelope(pan)
    if case == REVEAL:
        return {**bindings, "share_id": share.pk}, envelope(claim.version, reason_code="pay_winner"), None, claim

    from tests.fixed_roles.helpers import staff_account

    verifier = staff_account(world.space, "d07-prize-verifier", "event_manager")
    prize_claims.verify(event.pk, share.pk, actor=verifier, data=envelope(claim.version))
    body = envelope(award_id=award.pk, **payout_fields())
    if case == PAYOUT:
        return bindings, body, None, (award, team.leader_id)
    payout = payouts.record_payout(event.pk, actor=world.actor, data=body)
    row = HackathonPrizePayout.objects.get(pk=payout["id"])
    return {**bindings, "payout_id": row.pk}, envelope(reason="D07 reviewed reversal"), None, row


def control(case, world):
    if case in {CHOICE_SETTINGS, CHOICE_LIST, CHOICE_PAY}:
        return choice_control(case, world)
    return award_control(case, world)


def assert_control(case, data, witness):
    # 1290 sweep: prove the published winner, sealed payee, claim or linked reversal exactly; backend/apps/events/judging/peoples_choice_payouts.py:29-46, prize_claims.py:248-256 and payouts.py:156-178
    if case == CHOICE_SETTINGS:
        assert data["id"] > 0 and (data["event_id"], data["version"], data["enabled"], data["state"]) == (
            witness.pk, 1, True, "open")
    elif case == CHOICE_LIST:
        standing, _recipient = witness
        row, = data["winners"]
        assert (row["id"], row["prize_name"], row["amount_per_winner"], row["paid"]) == (
            standing.pk, standing.result.prize_name, standing.result.prize.amount_per_winner, False)
    elif case == REVEAL:
        assert data == {"share_id": witness.share_id, "country": "IN", "method": "upi",
                        "details": json.loads(DETAILS), "pan": "ABCDE1234F"}
    elif case == SPLIT:
        award, recipient = witness
        share, = data["shares"]
        assert (data["award_id"], data["split_open"]) == (award.pk, True)
        assert (share["member_id"], share["state"], Decimal(share["amount"])) == (
            recipient, "confirmed", award.prize.amount_per_winner)
    elif case == REVERSE:
        assert (data["kind"], data["reverses_id"], data["ledger_entry_id"], data["recipient_id"]) == (
            "reversal", witness.pk, witness.ledger_entry_id, witness.recipient_id)
    else:
        row, recipient = witness
        award_id, standing_id = (row.pk, None) if case == PAYOUT else (None, row.pk)
        assert (data["award_id"], data["peoples_choice_standing_id"], data["recipient_id"], data["kind"]) == (
            award_id, standing_id, recipient, "payout")
        assert Decimal(data["amount"]) == Decimal("10.00") and data["ledger_entry_id"] > 0
