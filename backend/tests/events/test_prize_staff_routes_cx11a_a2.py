"""A2 staff prize commands retain money traces; a phone is refused before anything happens (decision 2471)."""
from decimal import Decimal

import pytest
from django.utils import timezone

from tests.events.prize_world_cx11a_a2 import paid, prize
from tests.events.route_helpers_cx11a_a2 import (
    audits, command, cycle, judging_switches, missing_event, model, send,
)
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["prize-split", "prize-payouts", "prize-payouts-reverse",
                                      "prize-fulfil", "prize-forfeit", "prize-recovery-resolve"])
def test_staff_prize_commands_preserve_exact_outcome_expense_and_audit(operation, native, encrypted_pii):
    space, client, foreign, rows = prepared_world(native, encrypted_pii)
    award, share, claim = prize(rows, claim=True, old=operation == "prize-forfeit",
        item=operation == "prize-fulfil")
    actor, event = rows["role"].member, rows["event"]
    kwargs, body, expected = {"pk": event.pk}, command(0), 201
    if operation == "prize-split":
        kwargs["award_id"] = award.pk
        body["shares"] = [{"member_id": share.member_id, "amount": "10.00"}]
        action, expected = "split_recorded", 200
    elif operation == "prize-payouts":
        body.update(award_id=award.pk, method="bank_transfer", reference="A2 HTTP payout",
            paid_on=timezone.localdate().isoformat(), tds_amount="0")
        action = "payout_recorded"
    elif operation in ("prize-payouts-reverse", "prize-recovery-resolve"):
        payment = paid(rows, award)
        if operation.endswith("reverse"):
            kwargs["payout_id"] = payment["id"]
            body["reason"] = "A2 correction"
            action, expected = "payout_reversed", 200
        else:
            from apps.events.judging.prize_outcomes import open_recovery_row
            payout = model("HackathonPrizePayout").objects.get(pk=payment["id"])
            opened = open_recovery_row(event=event, payout=payout, actor=actor,
                note="A2 recorded recovery", reason="disqualified")
            kwargs["outcome_id"] = opened.pk
            body.update(outcome="repaid", method="bank_transfer", reference="A2 receipt",
                happened_on=timezone.localdate().isoformat())
            action = "recovery_repaid"
    elif operation == "prize-fulfil":
        kwargs["award_id"] = award.pk
        body.update(method="handed_over", reference="A2 desk", happened_on=timezone.localdate().isoformat())
        action = "fulfilled"
    else:
        kwargs["award_id"] = award.pk
        body["note"] = "A2 expired claim window"
        action = "forfeited"

    def inspect(response):
        assert audits(space, actor, "event.prize." + action).count() == 1
        assert model("EventAward").objects.filter(pk=award.pk, result__content_sha256="d" * 64).count() == 1
        if operation == "prize-split":
            shares = model("HackathonPrizeShare").objects.filter(award=award)
            assert list(shares.values_list("member_id", "amount", "state", "proposed_by_id")) == [
                (share.member_id, Decimal("10"), "confirmed", actor.pk)]
            assert [row["member_id"] for row in response.data["shares"]] == [share.member_id]
        elif operation in ("prize-payouts", "prize-payouts-reverse"):
            saved = model("HackathonPrizePayout").objects.get(pk=response.data["id"])
            assert (saved.award_id, saved.recipient_id, saved.amount, saved.tds_amount, saved.net_amount) == (
                award.pk, share.member_id, Decimal("10"), Decimal("0"), Decimal("10"))
            ledger = saved.ledger_entry
            assert (ledger.kind, ledger.amount) == ("expense", Decimal("10"))
            if operation.endswith("reverse"):
                assert (saved.kind, saved.reverses_id) == ("reversal", payment["id"])
                assert model("HackathonPrizePayout").objects.filter(event=event).count() == 2
                assert ledger.voided_at is not None
            else:
                assert (saved.kind, ledger.domain, ledger.category) == ("payout", "events", "prize")
                assert model("HackathonPrizePayout").objects.filter(event=event).count() == 1
                claim.refresh_from_db()
                assert claim.cleared_at is not None
        else:
            outcome = model("HackathonPrizeOutcome").objects.get(pk=response.data["id"])
            assert (outcome.award_id, outcome.kind, outcome.recorded_by_id) == (award.pk,
                {"prize-fulfil": "fulfilled", "prize-forfeit": "forfeited",
                 "prize-recovery-resolve": "recovery_repaid"}[operation], actor.pk)
            if operation == "prize-recovery-resolve":
                assert (outcome.resolves_id, outcome.amount, outcome.ledger_entry.amount,
                    outcome.ledger_entry.category) == (opened.pk, Decimal("10"), Decimal("10"), "prize_recovery")
                assert outcome.ledger_entry.kind == "receipt"
            else:
                assert outcome.ledger_entry_id is None

    if native:
        before = domain_snapshot()
        device_scope = "permission_denied"  # the device's own space is checked first
        for caller, target, code in ((client, kwargs, "full_session_required"), (foreign, kwargs, device_scope),
                                     (client, missing_event(kwargs), device_scope)):
            with no_domain_writes():
                refused = send(caller, "admin-" + operation, target, body)
            assert response_pair(refused) == (403, code), refused.data
        assert domain_snapshot() == before
        return
    features = ["events.prize_payouts", "events.hackathons"]
    if operation in ("prize-split", "prize-forfeit"):
        features.append("events.prize_claims")
    cycle(space, client, foreign, "admin-" + operation, kwargs, body, inspect, status=expected,
          switches=judging_switches(features[0], *features[1:], concealed=True), missing_kwargs=missing_event(kwargs))
