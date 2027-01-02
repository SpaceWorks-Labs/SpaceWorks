"""Prize money after every order of events: paid, disqualified, withdrawn, reinstated, corrected, paid back, undone.

Every sequence of up to four events that the app accepts is played against the real services, for a judged prize and for
People's choice. After each event the payouts, repayments and recoveries are added up here, without the app's own rules:
* nobody who may have the prize holds more than the prize;
* money in the hands of a team that may not have the prize now has an open recovery;
* no other money is asked for.
A refused event changes nothing, so the sequences behind it are the shorter ones.
"""
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import transaction
from rest_framework.exceptions import APIException

from apps.events.judging import peoples_choice_payouts
from apps.events.judging.models_payouts import HackathonPrizePayout
from apps.events.judging.models_peoples_choice import PeoplesChoiceStanding
from apps.events.judging.models_prize_money import HackathonPrizeOutcome
from apps.events.judging.models_results import EventAward, EventResultRound
from apps.events.judging.prize_reads import current_awards
from apps.events.judging.projections import round_calculation
from apps.events.judging.results_workflow import finalize, publish
from apps.events.submissions import workflow
from tests.hackmoney_local.prize_helpers import pay, user, winning_award
from tests.l21b_local.test_finalists_and_rounds import assign_all, close_and_finalize, score_all, weighted_round
from tests.l21b_local.test_money_and_switches import command, world  # noqa: F401
from tests.parity_0120.fix_hack.test_payout_flows_db import correct_and_publish, moderate, with_stage
from tests.payments.test_ledger_source_voids import _repay, _void
from tests.peoples_choice_local.test_prize_money_rules import _pay as pay_choice
from tests.peoples_choice_local.test_prize_money_rules import world as choice_world  # noqa: F401

LENGTH = 4
EVERY = ("pay", "disqualify", "withdraw", "reinstate", "correct_away", "correct_back", "repay", "void_repayment")


class Refused(Exception):
    """The app answered with a refusal, or there is nothing to do this to."""


class Prize:
    def __init__(self, world, source, amount, leader):
        self.world, self.amount, self.leader = world, amount, leader
        self.own = source.submission_snapshot
        self.project = with_stage(world, source)
        self.judged = isinstance(source, EventAward)
        self.other = next(pk for pk in world.snapshots if pk != self.own.pk) if self.judged else None
        if self.judged:
            world.ports.snapshot = self._snapshot
            world.ports.snapshots = lambda event_id, stage_id=None: tuple(map(self._snapshot, world.ports.snaps))

    def _snapshot(self, pk):
        """What the judging side sees of a project; the helper's own table does not follow a disqualification."""
        seen = self.world.ports.snaps[pk]
        return replace(seen, eligible=self._in_the_event()) if pk == self.own.pk else seen

    def _in_the_event(self):
        self.project.refresh_from_db()
        return self.project.triage == "eligible" and self.project.state != "withdrawn"

    def pay(self):
        if self.judged:
            pay(self.world, current_awards(self.world.event).get())
        elif peoples_choice_payouts.payable(self.world.event.pk, actor=self.world.manager):
            pay_choice(self.world)
        else:
            raise Refused

    def disqualify(self):
        moderate(self.world, self.project, "triage", triage="ineligible")

    def withdraw(self):
        self.project.refresh_from_db()
        if self.project.state == "withdrawn":
            raise Refused
        workflow.command(actor=user(self.leader), event_id=self.world.event.pk, team_id=self.project.team_id,
                         action="withdraw", operation_id=uuid4(), expected_version=self.project.version)

    def reinstate(self):
        moderate(self.world, self.project, "reinstate")

    def _correct(self, now, then):
        award = current_awards(self.world.event).get()
        if award.submission_snapshot_id != now:
            raise Refused
        rounds = EventResultRound.objects.filter(result=award.result)
        if any(not round_calculation(row.round)["coverage_complete"] for row in rounds):
            self._judge_again(award, then)
        else:
            correct_and_publish(self.world, award, then)

    def _judge_again(self, award, winner):
        """A project that was out and came back has lost its reviews, so staff judge in a new round."""
        again = weighted_round(self.world, f"again-{award.result.version}")
        assign_all(self.world, again)
        score_all(self.world, again, {pk: 5 if pk == winner else 2 for pk in self.world.snapshots})
        close_and_finalize(self.world, again)
        result = finalize(self.world.event.pk, actor=self.world.manager, correction=True, data=command(
            award.result.version, round_ids=[again.pk], integrity_reviewed=True, reason="Judged again",
            awards=[{"prize_id": award.prize_id, "snapshot_id": winner, "rank": 1}]))
        publish(self.world.event.pk, actor=self.world.manager,
                data=command(result["version"], result_revision_id=result["id"]))

    def correct_away(self):
        self._correct(self.own.pk, self.other)

    def correct_back(self):
        self._correct(self.other, self.own.pk)

    def repay(self):
        if not _open():
            raise Refused
        _repay(self.world)

    def void_repayment(self):
        repaid = HackathonPrizeOutcome.objects.filter(kind="recovery_repaid", ledger_entry__voided_at=None).last()
        if repaid is None or _void(self.world, repaid.ledger_entry_id).status_code == 409:
            raise Refused

    def holder(self):
        """The snapshot that may have the prize now, if any: the published winner, unless it is out."""
        now = current_awards(self.world.event).get().submission_snapshot_id if self.judged else self.own.pk
        return None if now == self.own.pk and not self._in_the_event() else now


def _open():
    return list(HackathonPrizeOutcome.objects.filter(kind="recovery_opened", resolution=None).values_list("payout_id", flat=True))


def _wrong(prize):
    """What is not right about the money now, in words; empty when everything is."""
    returned = set(HackathonPrizeOutcome.objects.filter(
        kind="recovery_repaid", ledger_entry__voided_at=None).values_list("payout_id", flat=True))
    asked, holder, kept, wrong = _open(), prize.holder(), {}, []
    for payout in HackathonPrizePayout.objects.filter(kind="payout", reversal=None).select_related(
            "award", "peoples_choice_standing"):
        snapshot = (payout.award or payout.peoples_choice_standing).submission_snapshot_id
        owes = payout.pk not in returned and snapshot != holder
        if asked.count(payout.pk) != owes:
            wrong.append("no recovery for money that is not theirs" if owes else "asked for money that is not owed")
        if payout.pk not in returned:
            kept[snapshot] = kept.get(snapshot, Decimal("0")) + payout.amount
    if any(amount > prize.amount for amount in kept.values()):
        wrong.append("paid more than the prize")
    return wrong


def _play(prize, events, done, wrong, accepted):
    for name in events:
        before = transaction.savepoint()  # not `atomic()`: the services refuse to start inside somebody's transaction
        try:
            getattr(prize, name)()
        except (Refused, APIException):
            transaction.savepoint_rollback(before)
            continue
        path = (*done, name)
        accepted.append(path)
        found = _wrong(prize)
        if found:
            wrong[path] = found  # longer sequences would only repeat it
        elif len(path) < LENGTH:
            _play(prize, events, path, wrong, accepted)
        transaction.savepoint_rollback(before)


def _check(prize, events):
    wrong, accepted = {}, []
    _play(prize, events, (), wrong, accepted)
    shortest = sorted(wrong.items(), key=lambda row: (len(row[0]), row[0]))
    assert shortest == [], f"{len(accepted)} sequences played"
    assert {name for path in accepted for name in path} == set(events), "every event was accepted at least once"
    assert any(len(path) == LENGTH for path in accepted)


@pytest.fixture(autouse=True)
def admitted(monkeypatch):
    """The helper's teams were never admitted to the event one by one, which a withdrawal asks for."""
    monkeypatch.setattr("apps.events.hackathons.admission_workflow.require_team_eligible", lambda **kwargs: None)


@pytest.mark.django_db
def test_judged_prize_money_is_right_after_every_sequence(world):  # noqa: F811
    award, members = winning_award(world, second_member=False)
    _check(Prize(world, award, Decimal("1000.00"), members[0]), EVERY)


@pytest.mark.django_db
def test_peoples_choice_money_is_right_after_every_sequence(choice_world):  # noqa: F811
    standing = PeoplesChoiceStanding.objects.select_related("submission_snapshot").get(winner=True)
    leader = standing.submission_snapshot.sealed_member_ids[0]
    _check(Prize(choice_world, standing, Decimal("20000.00"), leader),
           tuple(name for name in EVERY if not name.startswith("correct")))
