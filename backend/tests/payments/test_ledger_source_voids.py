"""Voiding a ledger entry never leaves the workflow that recorded it with a state that lost its money.

`ledger_sources.SOURCES` lists every source and what a void of its entry does at the other end. These tests derive the
sources, the rows that point at an entry and the callers of `ledger_api.void` from the code, so a new one turns red here.
"""
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from django.apps import apps as django_apps
from django.utils import timezone

from apps.events.judging import peoples_choice_money, prize_lineage, prize_outcomes, prize_reads, prize_shares
from apps.events.judging.models_peoples_choice import PeoplesChoiceStanding
from apps.events.judging.models_payouts import HackathonPrizePayout
from apps.events.judging.models_prize_money import HackathonPrizeOutcome
from apps.events.judging.payout_split import award_status
from apps.events.submissions.models_projects import SubmissionSnapshot
from apps.payments import ledger_api, ledger_sources
from apps.payments.ledger_sources import BOTH, FOLLOWS, NO_STATE, REFUSED, SOURCES
from apps.payments.models_ledger_entries import LedgerEntry
from tests.hackmoney_local.prize_helpers import pay, winning_award
from tests.l21b_local.test_money_and_switches import command, payouts, world  # noqa: F401
from tests.parity_0120.fix_hack.test_payout_flows_db import correct_and_publish, moderate, with_stage
from tests.payments.test_ledger_source_sessions import _calls
from tests.peoples_choice_local.test_prize_money_rules import _pay as pay_choice
from tests.peoples_choice_local.test_prize_money_rules import world as choice_world  # noqa: F401
from tests.stage4.helpers import bearer_client

TESTS = Path(__file__).resolve().parents[1]
PRIZE, TRIP, REPAID = "events.prize_payout", "events.reimbursement_direct_booking", "events.prize_recovery"
#: Each row that points at a ledger entry, and the source that writes it.
HOLDERS = {"events.HackathonPrizePayout": PRIZE, "events.HackathonPrizeOutcome": REPAID, "maintenance.IssueReport": "repairs.payout"}
#: Where a void is seen at the other end. A source whose other end keeps no state needs no test.
PROOF = {
    "procurement.to_buy": "payments/test_ledger_source_voids.py::test_a_voided_purchase_is_not_recorded_any_more",
    "repairs.payout": "maintenance/test_issue_closed_states_gmach3.py::test_a_voided_payout_can_be_recorded_again",
    "cash_handover": "payments/test_ledger_source_voids.py::test_a_voided_hand_over_is_cash_in_hand_again",
    PRIZE: "payments/test_ledger_source_voids.py::test_a_paid_prize_is_undone_at_the_prize",
    TRIP: "payments/test_ledger_source_sessions.py::test_an_entry_shows_in_the_session_of_its_workflow",
    REPAID: "payments/test_ledger_source_voids.py::test_a_voided_repayment_opens_the_recovery_again",
}


def test_every_row_that_points_at_a_ledger_entry_belongs_to_a_listed_source():
    found = {model._meta.label for model in django_apps.get_models() for field in model._meta.get_fields()
             if field.concrete and field.related_model is LedgerEntry}
    assert found == set(HOLDERS) and set(HOLDERS.values()) <= set(SOURCES)
    assert all(SOURCES[source].on_void != NO_STATE for source in HOLDERS.values())


def test_every_source_says_what_a_void_does_and_a_test_shows_it():
    assert {source.on_void for source in SOURCES.values()} == {NO_STATE, FOLLOWS, REFUSED, BOTH}
    assert {kind for kind, source in SOURCES.items() if source.on_void != NO_STATE} == set(PROOF)
    for kind, source in SOURCES.items():
        assert bool(source.row) == (source.on_void in (REFUSED, BOTH)), kind
        assert bool(source.tab and source.sentence) == (source.on_void == REFUSED), kind
        assert bool(source.void) == (source.on_void == BOTH), kind
    for place in PROOF.values():
        path, text = place.split("::")
        assert text in (TESTS / path).read_text(encoding="utf8"), place


def test_an_entry_is_voided_only_by_its_workflow_or_through_the_list_of_sources():
    callers = {path.name for path, _call, _tree in _calls("void")}
    assert callers == {"ledger_sources.py", "payouts.py", "direct_booking.py", "prize_repayment_void.py"}


def _void(world, entry_id):
    world.space.enabled_modules = sorted({*world.space.enabled_modules, "payments"})
    world.space.enabled_features = sorted({*world.space.enabled_features, "finance.ledger"})
    world.space.save(update_fields=["enabled_modules", "enabled_features"])
    return bearer_client(world.manager).post(f"/api/v1/admin/makerspace/{world.space.pk}/finance/entries/{entry_id}/void",
                       {"reason": "Entered by mistake"}, format="json")


def _disqualify(world, award):
    project = with_stage(world, award)
    moderate(world, project, "triage", triage="ineligible")
    return project


def _open():
    return HackathonPrizeOutcome.objects.filter(kind="recovery_opened", resolution__isnull=True)


def _repay(world, amount_back="RET-1", outcome="repaid"):
    data = {"outcome": outcome, "happened_on": "2026-11-06", **(
        {"method": "bank_transfer", "reference": amount_back} if outcome == "repaid" else {"note": "Never owed"})}
    return prize_outcomes.resolve_recovery(world.event.pk, _open().get().pk, actor=world.manager, data=command(0, **data))


@pytest.mark.django_db
def test_a_paid_prize_is_undone_at_the_prize(world):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    row = pay(world, award)
    refused = _void(world, row["ledger_entry_id"])
    assert (refused.status_code, refused.data["code"]) == (409, "ledger_entry_undone_elsewhere")
    assert refused.data["undo_path"] == f"/admin/events?event={world.event.pk}&eventTab=judging"
    assert LedgerEntry.objects.get(pk=row["ledger_entry_id"]).voided_at is None


@pytest.mark.django_db
def test_a_payout_whose_entry_is_already_void_can_be_reversed_and_paid_again(world):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    row = pay(world, award)
    entry = LedgerEntry.objects.get(pk=row["ledger_entry_id"])
    ledger_api.void(entry, world.manager, "Voided on its own")
    reversal = payouts.reverse_payout(world.event.pk, row["id"], actor=world.manager, data=command(0, reason="Wrong account"))
    entry.refresh_from_db()
    assert (reversal["kind"], entry.void_reason) == ("reversal", "Voided on its own")
    again = pay(world, award)
    assert LedgerEntry.objects.get(pk=again["ledger_entry_id"]).voided_at is None


@pytest.mark.django_db
def test_a_voided_repayment_opens_the_recovery_again(world):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    first = pay(world, award)
    _disqualify(world, award)
    repaid = _repay(world)
    assert prize_reads.prize_pool(world.event)["recovered"] == Decimal("1000.00") and award_status(award) == "forfeited"
    answer = _void(world, repaid["ledger_entry_id"])
    assert answer.status_code == 200 and answer.data["voided_at"]
    # The payout stands again, so the prize is not owed and cannot be paid twice; the money is asked for again.
    payout = HackathonPrizePayout.objects.get(pk=first["id"])
    pool = prize_reads.prize_pool(world.event)
    assert (prize_lineage.recovery_of(payout), award_status(award), pool["recovered"], pool["owed"]) == (
        "open", "paid", Decimal("0"), Decimal("0"))
    again = _repay(world, "RET-2")
    assert LedgerEntry.objects.get(pk=again["ledger_entry_id"]).voided_at is None
    assert prize_lineage.recovery_of(payout) == "repaid" and not _open().exists()


@pytest.mark.django_db
def test_a_payout_can_be_reversed_after_its_mistaken_repayment_is_voided(world):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    first = pay(world, award)
    _disqualify(world, award)
    assert _void(world, _repay(world)["ledger_entry_id"]).status_code == 200
    _repay(world, outcome="waived")
    payouts.reverse_payout(world.event.pk, first["id"], actor=world.manager, data=command(0, reason="Wrong account"))
    assert not LedgerEntry.objects.filter(makerspace=world.space, voided_at__isnull=True,
                                          category__in=("prize", "prize_recovery")).exists()


def _stands(payout_id, recovery):
    """The payout stands, and `recovery` says whether the money is asked for."""
    payout = HackathonPrizePayout.objects.get(pk=payout_id)
    assert (prize_lineage.recovery_of(payout), _open().count()) == (recovery, 1 if recovery == "open" else 0)
    assert prize_lineage.standing(HackathonPrizePayout.objects.filter(pk=payout_id)).exists()
    assert payouts.projection(payout)["allowed_actions"] == ([] if recovery == "open" else ["reverse"])


def _paid_once(pay_again):
    with pytest.raises(payouts.ProgrammeError) as twice:
        pay_again()
    assert twice.value.detail["code"] == "payout_exists"


@pytest.mark.django_db
@pytest.mark.parametrize("out_again", [False, True])
def test_a_team_that_was_let_back_in_owes_the_money_only_when_it_is_out_again(world, out_again):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    first = pay(world, award)
    project = _disqualify(world, award)
    repaid = _repay(world)
    moderate(world, project, "reinstate")
    if out_again:
        moderate(world, project, "triage", triage="ineligible")
        assert not _open().exists()  # the money is back, as far as anybody knows
    assert _void(world, repaid["ledger_entry_id"]).status_code == 200
    _stands(first["id"], "open" if out_again else None)
    if not out_again:  # paid once, and the next disqualification asks for it
        _paid_once(lambda: pay(world, award))
        moderate(world, project, "triage", triage="ineligible")
        _stands(first["id"], "open")


@pytest.mark.django_db
@pytest.mark.parametrize("repaid_before", [False, True])
def test_a_prize_that_a_correction_gives_back_is_not_asked_for(world, repaid_before):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    first, own = pay(world, award), award.submission_snapshot_id
    other = correct_and_publish(world, award, next(pk for pk in world.snapshots if pk != own))
    _stands(first["id"], "open")
    repaid = _repay(world) if repaid_before else None
    correct_and_publish(world, other, own)
    if repaid_before:
        assert _void(world, repaid["ledger_entry_id"]).status_code == 200
    _stands(first["id"], None if repaid_before else "reinstated")


@pytest.mark.django_db
def test_a_repayment_stays_while_the_prize_is_paid_again(world):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    first = pay(world, award)
    project = _disqualify(world, award)
    repaid = _repay(world)
    moderate(world, project, "reinstate")
    second = pay(world, award)
    refused = _void(world, repaid["ledger_entry_id"])
    assert (refused.status_code, refused.data["code"]) == (409, "prize_paid_again")
    assert LedgerEntry.objects.get(pk=repaid["ledger_entry_id"]).voided_at is None
    payouts.reverse_payout(world.event.pk, second["id"], actor=world.manager, data=command(0, reason="Sent back"))
    assert _void(world, repaid["ledger_entry_id"]).status_code == 200
    _stands(first["id"], None)


@pytest.mark.django_db
@pytest.mark.parametrize("since", ["same member", "other share", "other member has all", "split later"])
def test_a_repayment_of_a_split_prize_is_voided_only_while_the_prize_has_room(world, since):  # noqa: F811
    award, members = winning_award(world)
    shares = [{"member_id": members[0], "amount": "600.00"}, {"member_id": members[1], "amount": "400.00"}]

    def split(rows):
        prize_shares.record_split(world.event.pk, award.pk, actor=world.manager, data=command(0, shares=rows))
    if since != "split later":
        split(shares)
    first = pay(world, award, members[0], **({"amount": "1500.00"} if since == "split later" else {}))
    project = _disqualify(world, award)
    repaid = _repay(world)
    moderate(world, project, "reinstate")
    if since == "same member":
        pay(world, award, members[0])
    elif since == "other share":
        pay(world, award, members[1])
    elif since == "other member has all":
        split([{"member_id": members[1], "amount": "1000.00"}])
        pay(world, award, members[1])
    else:
        split(shares)
    answer = _void(world, repaid["ledger_entry_id"])
    if since in ("other share", "split later"):
        assert answer.status_code == 200, answer.data
        _stands(first["id"], None)
    else:
        assert (answer.status_code, answer.data["code"]) == (409, "prize_paid_again")
    assert award_status(award) == ("part_paid" if since == "same member" else "paid")


@pytest.mark.django_db
@pytest.mark.parametrize("back_in", [False, True])
def test_a_peoples_choice_repayment_follows_the_same_rule(choice_world, back_in):  # noqa: F811
    world = choice_world  # noqa: F811
    _winner, row = pay_choice(world)
    project = _disqualify(world, PeoplesChoiceStanding.objects.get(winner=True))
    repaid = _repay(world)
    if back_in:
        moderate(world, project, "reinstate")
        second = pay_choice(world)[1]
        assert _void(world, repaid["ledger_entry_id"]).data["code"] == "prize_paid_again"
        payouts.reverse_payout(world.event.pk, second["id"], actor=world.manager, data=command(0, reason="Sent back"))
    assert _void(world, repaid["ledger_entry_id"]).status_code == 200
    _stands(row["id"], None if back_in else "open")
    if back_in:
        _paid_once(lambda: pay_choice(world))
    assert peoples_choice_money.owed(world.event) == Decimal("0")


@pytest.mark.django_db
def test_an_entry_whose_workflow_is_gone_is_voided_in_the_ledger(world, monkeypatch):  # noqa: F811
    """A purged module takes its rows along and leaves the ledger, so nothing else can undo the entry."""
    entry = ledger_api.record_expense(world.space, "events", None, 8, "inr", "upi", "", None, TRIP, str(uuid4()),
                                      world.manager, entry_date=timezone.localdate(), event=world.event)
    assert ledger_sources.undo_paths([entry]) == {}
    with monkeypatch.context() as phone:  # shown there, but undone there only by its own workflow
        phone.setattr("apps.payments.payout_session.full_session", lambda request: False)
        on_phone = _void(world, entry.pk)
    assert (on_phone.status_code, on_phone.data["code"]) == (403, "full_session_required")
    assert _void(world, entry.pk).status_code == 200


@pytest.mark.django_db
def test_a_voided_hand_over_is_cash_in_hand_again(world):  # noqa: F811
    from apps.operations.reports_cash_in_hand import _collectors
    from apps.payments.cash_handover import record_cash_handover
    entry = record_cash_handover(actor=world.manager, space=world.space, collector=world.manager, amount=Decimal("5"),
                                 currency="inr")
    assert _collectors(world.space, None)[(world.manager.pk, "inr")]["handed_over"] == Decimal("5")
    assert _void(world, entry.pk).status_code == 200
    assert not _collectors(world.space, None)


@pytest.mark.django_db
def test_a_voided_purchase_is_not_recorded_any_more(world):  # noqa: F811
    from apps.procurement.models import ToBuyItem
    from apps.procurement.services_bought import SOURCE_KIND, purchase_recorded
    item = ToBuyItem.objects.create(makerspace=world.space, name="Solder", quantity=1, kind="hardware")
    entry = ledger_api.record_expense(world.space, "inventory", None, 8, "inr", "upi", "", None, SOURCE_KIND, item.pk,
                                      world.manager, category="to_buy")
    assert purchase_recorded(item)
    assert _void(world, entry.pk).status_code == 200
    assert not purchase_recorded(item)
