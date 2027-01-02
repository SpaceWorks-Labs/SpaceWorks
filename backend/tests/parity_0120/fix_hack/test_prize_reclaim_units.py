"""screens-03-r4 F1 (decision 2354) without a database: the real window, claim and forfeit functions, stubbed rows."""
from unittest.mock import create_autospec
from pkgutil import resolve_name
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.events.judging import prize_claims, prize_outcomes, prize_reclaim
from apps.events.judging.errors import ProgrammeError
from apps.events.submissions import entry_fees

NOW = datetime(2026, 12, 20, 12, tzinfo=dt_timezone.utc)
DAY = timedelta(days=1)
WINNER, OTHER = 7, 8
EVENT = SimpleNamespace(pk=1, makerspace=SimpleNamespace(timezone="UTC"), makerspace_id=3, timezone_name="UTC")
AWARD = SimpleNamespace(pk=2, prize_id=5, submission_snapshot_id=10)


class Rows(list):
    """A queryset that answers every narrowing with itself; the values are what the test says is stored."""
    def filter(self, *a, **kw): return self
    def values_list(self, *a, **kw): return self
    def select_for_update(self): return self
    def first(self): return self[0] if self else None
    def exists(self): return bool(self)


def paid_day_10(*, reversed_on=None, repaid_on=None, reinstated_on=None):
    """One payout of day 10 to the winner, and what became of it: (payout rows, outcome rows)."""
    rows = Rows([(4, "payout", None, 5, 100, WINNER, NOW - 10 * DAY)])
    if reversed_on:
        rows.append((6, "reversal", 4, 5, 100, WINNER, reversed_on))
    outcomes = Rows([(4, "recovery_repaid", repaid_on)] if repaid_on else [])
    if reinstated_on:
        outcomes.append((4, "reinstated", reinstated_on))
    return rows, outcomes


@pytest.fixture
def money(monkeypatch):
    """The ordinary window closed six days ago; `money(...)` says what happened to the winner's payout."""
    monkeypatch.setattr(prize_claims, "claim_deadline", lambda event: NOW - 6 * DAY)
    monkeypatch.setattr("apps.events.judging.options.option", lambda event, key: {"prize_claim_days": 14}[key])
    monkeypatch.setattr("apps.events.judging.prize_lineage.lineage_ids", lambda award: [award.pk])
    can_win = Mock(return_value=True)
    monkeypatch.setattr("apps.events.judging.provider_values.snapshot_is_eligible", can_win)

    def stored(**what):
        rows, outcomes = paid_day_10(**what)
        monkeypatch.setattr(prize_reclaim, "HackathonPrizePayout", SimpleNamespace(objects=rows))
        monkeypatch.setattr(prize_reclaim, "HackathonPrizeOutcome", SimpleNamespace(objects=outcomes))
    stored.can_win = can_win
    return stored


def share(member, created=NOW - 15 * DAY, state="proposed"):
    return SimpleNamespace(pk=member, member_id=member, state=state, created_at=created, version=1)


def test_a_bounced_transfer_starts_a_window_of_the_usual_length_for_that_person_only(money):
    money(reversed_on=NOW)
    assert prize_reclaim.claim_window(EVENT, AWARD, share(WINNER)) == NOW + 14 * DAY
    assert prize_reclaim.claim_window(EVENT, AWARD, share(OTHER)) == NOW - 6 * DAY  # never paid: the ordinary window
    assert prize_reclaim.claim_window(EVENT, AWARD) == NOW + 14 * DAY  # the whole prize waits for that person


def test_a_reinstated_winner_counts_from_the_reinstatement_not_from_the_repayment(money):
    money(repaid_on=NOW - 5 * DAY, reinstated_on=NOW)
    assert prize_reclaim.claim_window(EVENT, AWARD, share(WINNER)) == NOW + 14 * DAY


def test_a_payout_that_stands_or_a_team_that_cannot_win_gets_no_fresh_window(money):
    money(reinstated_on=NOW)  # reinstated, but the money never came back
    assert prize_reclaim.claim_window(EVENT, AWARD, share(WINNER)) == NOW - 6 * DAY
    money(repaid_on=NOW)
    money.can_win.return_value = False
    assert prize_reclaim.claim_window(EVENT, AWARD, share(WINNER)) == NOW - 6 * DAY


def test_a_share_made_after_the_money_came_back_can_be_claimed_too(money):
    money(repaid_on=NOW - DAY)
    assert prize_reclaim.claim_window(EVENT, AWARD, share(OTHER, created=NOW)) == NOW + 13 * DAY


def test_without_a_claim_window_nothing_closes(money, monkeypatch):
    monkeypatch.setattr(prize_claims, "claim_deadline", lambda event: None)
    money(reversed_on=NOW)
    assert prize_reclaim.claim_window(EVENT, AWARD, share(WINNER)) is None


# --- the claim and the forfeit ask that window ---------------------------------------------------------

@pytest.fixture
def commands(money, monkeypatch):
    @contextmanager
    def opened(*args, **kwargs):
        yield EVENT

    @contextmanager
    def opened_pair(*args, **kwargs):
        yield EVENT, None

    @contextmanager
    def key(*args, **kwargs):
        yield

    run = lambda *args, run, **kwargs: run()  # noqa: E731
    for module in (prize_claims, prize_outcomes):
        monkeypatch.setattr(module, "command", run)
        monkeypatch.setattr(module, "timezone", SimpleNamespace(now=lambda: NOW))
    monkeypatch.setattr(prize_claims, "_member_mutation", opened)
    monkeypatch.setattr(prize_outcomes, "mutation", opened_pair)
    monkeypatch.setattr(prize_outcomes, "recorder_owner", lambda *a, **kw: None)
    monkeypatch.setattr(prize_claims, "validated", lambda serializer, data: data)
    monkeypatch.setattr(prize_outcomes, "validated", lambda serializer, data: data)
    monkeypatch.setattr("apps.events.judging.prize_access.event_for_money", lambda actor, pk: EVENT)
    monkeypatch.setattr("apps.events.judging.prize_access.read_key", key)
    monkeypatch.setattr("apps.events.judging.prize_shares.require_claims", lambda event: None)
    monkeypatch.setattr("apps.events.services_capabilities.admit_capabilities", create_autospec(resolve_name("apps.events.services_capabilities.admit_capabilities"), return_value=None))
    monkeypatch.setattr("apps.events.judging.payouts._published_award", lambda event, pk: AWARD)
    monkeypatch.setattr(prize_claims, "runtime", lambda: SimpleNamespace(
        snapshot=lambda pk: SimpleNamespace(member_ids=(WINNER, OTHER))))
    monkeypatch.setattr(prize_claims, "standing_payouts", lambda award: Rows())

    def holds(row):
        monkeypatch.setattr("apps.events.judging.payout_split.lineage_shares", lambda award: Rows([row]))
    return holds


def refusal(call):
    with pytest.raises(ProgrammeError) as refused:
        call()
    return refused.value.detail["code"]


def claim(member):
    return refusal(lambda: prize_claims.submit(1, 2, actor=SimpleNamespace(pk=member), data={}))


def test_the_winner_can_claim_again_and_a_member_who_never_claimed_cannot(money, commands):
    money(reversed_on=NOW)
    commands(share(WINNER))
    assert claim(WINNER) == "share_not_confirmed"  # past the closed window; the next check answers
    commands(share(OTHER))
    assert claim(OTHER) == "claim_window_closed"


def test_staff_cannot_forfeit_while_the_fresh_window_is_open(money, commands):
    money(reversed_on=NOW)
    commands(share(WINNER))
    forfeit = lambda pk: refusal(lambda: prize_outcomes.forfeit(  # noqa: E731
        1, 2, actor=object(), data={"share_id": pk, "note": "No answer"}))
    assert forfeit(WINNER) == "claim_window_open"
    commands(share(OTHER, state="forfeited"))
    assert forfeit(OTHER) == "already_settled"  # the ordinary window closed, so the next check answers


# --- reinstating and telling ---------------------------------------------------------------------------

def test_reinstating_runs_the_prize_step_also_for_a_project_without_a_paid_entry_fee(monkeypatch):
    step = Mock()
    monkeypatch.setattr(prize_reclaim, "on_team_reinstated_locked", step)
    monkeypatch.setattr("apps.payments.models.Payment", SimpleNamespace(objects=Rows()))
    actor, project = object(), SimpleNamespace(pk=9)
    assert entry_fees.on_reinstated(event=EVENT, project=project, actor=actor) is False
    step.assert_called_once_with(event=EVENT, project=project, actor=actor)


class Payouts(Rows):
    def order_by(self, *a): return self


@pytest.mark.parametrize("reversal, recovery, written", [(False, "repaid", 1), (True, None, 1), (False, None, 0)])
def test_reinstating_stores_the_moment_only_for_money_that_came_back(monkeypatch, reversal, recovery, written):
    payout = SimpleNamespace(pk=4, prize_id=5, award_id=2, award=AWARD, recipient_id=WINNER, amount=100, currency="inr",
                             peoples_choice_standing_id=None)
    row, told, audit = Mock(return_value=SimpleNamespace(pk=30)), Mock(), Mock()
    monkeypatch.setattr(prize_outcomes, "project_payouts", lambda event, project: Payouts([payout]))
    monkeypatch.setattr(prize_outcomes, "_row", row)
    monkeypatch.setattr("apps.events.judging.prize_lineage.recovery_of", lambda payout: recovery)
    monkeypatch.setattr(prize_reclaim, "HackathonPrizePayout", SimpleNamespace(objects=Rows([1] if reversal else [])))
    monkeypatch.setattr(prize_reclaim, "tell_paid_again", told)
    monkeypatch.setattr(prize_reclaim, "record", audit)
    prize_reclaim.on_team_reinstated_locked(event=EVENT, project=object(), actor=object())
    assert row.call_count == told.call_count == audit.call_count == written
    if written:
        assert row.call_args.args[2] == "reinstated" and row.call_args.kwargs["payout"] is payout
        assert audit.call_args.args[1] == "event.prize.reinstated"


@pytest.mark.parametrize("winner", [True, False])
def test_reinstating_closes_the_money_still_owed_back_and_tells_the_winner(monkeypatch, winner):
    """screens-03-r4 F2, also for a People's choice payout, which has no award; not when the prize is not theirs now."""
    payout = SimpleNamespace(pk=4, prize_id=5, award_id=None, award=None, recipient_id=WINNER, amount=100, currency="inr",
                             peoples_choice_standing_id=6, peoples_choice_standing=SimpleNamespace(winner=winner))
    opened, row, told, audit = SimpleNamespace(pk=20), Mock(return_value=SimpleNamespace(pk=30)), Mock(), Mock()
    monkeypatch.setattr(prize_outcomes, "project_payouts", lambda event, project: Payouts([payout]))
    monkeypatch.setattr(prize_outcomes, "_row", row)
    monkeypatch.setattr("apps.events.judging.prize_lineage.recovery_of", lambda payout: "open")
    monkeypatch.setattr(prize_reclaim, "HackathonPrizeOutcome", SimpleNamespace(objects=Payouts([opened])))
    monkeypatch.setattr("apps.events.judging.prize_notices.prize_step_notice", told)
    monkeypatch.setattr(prize_reclaim, "record", audit)
    prize_reclaim.on_team_reinstated_locked(event=EVENT, project=object(), actor=object())
    if not winner:
        assert row.call_count == audit.call_count == told.call_count == 0
        return
    assert row.call_args.args[2] == "reinstated" and row.call_args.kwargs["resolves"] is opened
    assert audit.call_count == 1
    told.assert_called_once_with(EVENT, WINNER, "prize_recovery_closed", 30)


def test_only_what_the_payment_left_behind_is_offered_again():
    from apps.events.judging.prize_claim_projection import kept_payee
    kept = kept_payee(SimpleNamespace(country="IN", method="upi", pan="ABCDE1234F", cleared_at=NOW, details=""))
    assert kept == {"country": "IN", "method": "upi", "tax_id_on_file": True}
    assert kept_payee(SimpleNamespace(cleared_at=None)) is None and kept_payee(None) is None


# --- a new split after the money came back (F3) ----------------------------------------------------------

def test_only_a_settled_prize_or_an_open_recovery_fixes_the_split(monkeypatch):
    from apps.events.judging import prize_shares
    from apps.events.judging.models_prize_money import HackathonPrizeOutcome
    monkeypatch.setattr("apps.events.judging.prize_lineage.lineage_ids", lambda award: [2])
    monkeypatch.setattr("apps.events.judging.prize_lineage.standing_payouts", lambda award: Rows())
    monkeypatch.setattr("apps.events.judging.payout_split.lineage_shares", lambda award: Payouts())
    monkeypatch.setattr(prize_shares, "_keep_paid_claims", lambda award, shares: {})
    asked = []

    def exists(queryset):
        asked.append(str(queryset.query))
        return False
    monkeypatch.setattr("django.db.models.query.QuerySet.exists", exists)
    assert prize_shares._replace(EVENT, AWARD, [], actor=None, confirmed_for=set()) == ([], [], [])
    sql, = asked
    assert HackathonPrizeOutcome._meta.db_table in sql
    assert all(kind in sql for kind in ("fulfilled", "sponsor_paid", "forfeited", "recovery_opened"))
    assert "IS NULL" in sql and not any(kind in sql for kind in ("recovery_repaid", "recovery_waived", "reinstated"))


def test_a_new_split_keeps_the_share_of_a_member_who_was_paid_before(monkeypatch):
    from apps.events.judging import prize_shares
    paid = SimpleNamespace(member_id=WINNER, state="confirmed", confirmed_at=NOW, version=3, save=Mock(), delete=Mock())
    never = SimpleNamespace(member_id=OTHER, save=Mock(), delete=Mock())
    monkeypatch.setattr("apps.events.judging.prize_lineage.lineage_ids", lambda award: [2])
    monkeypatch.setattr("apps.events.judging.models_payouts.HackathonPrizePayout", SimpleNamespace(objects=Rows([WINNER])))
    assert prize_shares._keep_paid_claims(AWARD, [paid, never]) == {WINNER: paid}
    assert (paid.state, paid.version, paid.delete.called) == ("declined", 4, False)
    never.delete.assert_called_once_with()
