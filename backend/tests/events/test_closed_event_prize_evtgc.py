"""EVT-GAP-C: the staff prize commands and claim verification on a CLOSED event (cancelled or completed).

Live proofs: `test_prize_staff_routes_cx11a_a2.py` and `test_prize_claim_preparation_cx11a.py`. These drive the same valid
bodies after the event is closed. Decided contract (decision 1172): none of these money commands reads `Event.status`; they
depend on the published result, the award and the ledger. So paying, reversing, fulfilling, forfeiting, splitting and
resolving a recovery, and verifying then revealing a claim, stay open on a cancelled or completed event exactly as on a live
one, and each still writes its one audit row and its ledger entry. Kept apart from the plain money tests because the prize
worlds import an autouse encrypted-PII fixture that would otherwise apply to every test in the module.
"""
from decimal import Decimal

import pytest
from django.utils import timezone

from tests.events.prize_world_cx11a_a2 import paid, prize
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.events.test_prize_claim_preparation_cx11a import DETAILS, PAN, finance_world  # noqa: F401
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


def close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("operation", ["prize-split", "prize-payouts", "prize-payouts-reverse",
                                      "prize-fulfil", "prize-forfeit", "prize-recovery-resolve"])
def test_prize_money_commands_still_apply_on_a_closed_event(operation, status, encrypted_pii):  # noqa: F811
    space, client, _foreign, rows = prepared_world(False, encrypted_pii)
    award, share, _claim = prize(rows, claim=True, old=operation == "prize-forfeit", item=operation == "prize-fulfil")
    actor, event = rows["role"].member, rows["event"]
    kwargs, body, expected = {"pk": event.pk}, command(0), 201
    today = timezone.localdate().isoformat()
    if operation == "prize-split":
        kwargs["award_id"] = award.pk
        body["shares"] = [{"member_id": share.member_id, "amount": "10.00"}]
        action, expected = "split_recorded", 200
    elif operation == "prize-payouts":
        body.update(award_id=award.pk, method="bank_transfer", reference="EVTGC closed payout", paid_on=today,
                    tds_amount="0")
        action = "payout_recorded"
    elif operation == "prize-payouts-reverse":
        kwargs["payout_id"] = paid(rows, award)["id"]
        body["reason"] = "EVTGC correction"
        action, expected = "payout_reversed", 200
    elif operation == "prize-recovery-resolve":
        from apps.events.judging.prize_outcomes import open_recovery_row
        payout = model("HackathonPrizePayout").objects.get(pk=paid(rows, award)["id"])
        opened = open_recovery_row(event=event, payout=payout, actor=actor, note="EVTGC recovery",
                                   reason="disqualified")
        kwargs["outcome_id"] = opened.pk
        body.update(outcome="repaid", method="bank_transfer", reference="EVTGC receipt", happened_on=today)
        action = "recovery_repaid"
    elif operation == "prize-fulfil":
        kwargs["award_id"] = award.pk
        body.update(method="handed_over", reference="EVTGC desk", happened_on=today)
        action = "fulfilled"
    else:
        kwargs["award_id"] = award.pk
        body["note"] = "EVTGC expired claim window"
        action = "forfeited"
    close(event, status)
    response = send(client, "admin-" + operation, kwargs, body)
    assert response_pair(response) == (expected, None), response.data
    assert audits(space, actor, "event.prize." + action).count() == 1
    payouts = model("HackathonPrizePayout").objects.filter(event=event)
    if operation == "prize-payouts":
        row = payouts.get(pk=response.data["id"])
        assert (row.kind, row.amount, row.ledger_entry.kind, row.ledger_entry.amount) == (
            "payout", Decimal("10"), "expense", Decimal("10"))
    elif operation == "prize-payouts-reverse":
        row = payouts.get(pk=response.data["id"])
        assert (row.kind, row.reverses_id, payouts.count()) == ("reversal", kwargs["payout_id"], 2)
        assert row.ledger_entry.voided_at is not None
    elif operation == "prize-split":
        assert list(model("HackathonPrizeShare").objects.filter(award=award).values_list(
            "member_id", "amount", "state")) == [(share.member_id, Decimal("10"), "confirmed")]
    else:
        outcome = model("HackathonPrizeOutcome").objects.get(pk=response.data["id"])
        assert outcome.kind == {"prize-fulfil": "fulfilled", "prize-forfeit": "forfeited",
                                "prize-recovery-resolve": "recovery_repaid"}[operation]
        assert (outcome.ledger_entry_id is None) == (operation != "prize-recovery-resolve")


@pytest.mark.parametrize("status", CLOSED)
def test_prize_claim_verify_then_reveal_still_apply_on_a_closed_event(status, finance_world):  # noqa: F811
    space, client, rows = finance_world
    event, share, actor = rows["event"], rows["share"], rows["role"].member
    kwargs = {"pk": event.pk, "share_id": share.pk}
    close(event, status)
    verified = send(client, "admin-prize-claim-verify", kwargs, command(1))
    assert response_pair(verified) == (200, None), verified.data
    assert (verified.data["state"], verified.data["version"], verified.data["verified"]) == ("verified", 2, True)
    revealed = send(client, "admin-prize-claim-reveal", kwargs, command(2, reason_code="pay_winner"))
    assert response_pair(revealed) == (200, None), revealed.data
    assert revealed.data == {"share_id": share.pk, "country": "IN", "method": "upi", "details": DETAILS, "pan": PAN}
    assert audits(space, actor, "event.prize.claim_verified").count() == 1
    assert audits(space, actor, "event.prize.claim_revealed").count() == 1
