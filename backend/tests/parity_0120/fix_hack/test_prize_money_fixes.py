"""Decision 301 review (FIX-HACK): double-pay lineage, maker-checker, precision, reversal block, notices.

Not run by the author (no Docker in the lane); they stub the seams so no database fixtures are needed.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.events.judging import payout_checks, prize_lineage, prize_precision
from apps.events.judging.errors import ProgrammeError


# --- double payment: payouts bind to (prize, team), never to one award row ---------------------------

class _Awards(list):
    def exclude(self, **kw):
        return _Awards(a for a in self if a.pk != kw["pk"])

    def values_list(self, name, flat):
        return [getattr(a, name) for a in self]


def _award(pk, prize_id, snapshot_id):
    return SimpleNamespace(pk=pk, prize_id=prize_id, submission_snapshot_id=snapshot_id,
                           result=SimpleNamespace(event_id=1))


def _teams(monkeypatch, teams):
    # `_team` is the one seam that maps an award to its team (the snapshot's submission); stub it, not the ORM.
    monkeypatch.setattr(prize_lineage, "_team", lambda award: teams[award.submission_snapshot_id])


def test_lineage_joins_awards_of_the_same_prize_and_team_across_revisions(monkeypatch):
    rev1, rev2, other_team = _award(1, 5, 10), _award(2, 5, 11), _award(3, 5, 12)
    teams = {10: 100, 11: 100, 12: 200}
    _teams(monkeypatch, teams)
    monkeypatch.setattr(prize_lineage.EventAward, "objects",
                        SimpleNamespace(filter=lambda **kw: _Awards(
                            row for row in (rev1, rev2, other_team) if (row.prize_id, teams[row.submission_snapshot_id])
                            == (kw["prize_id"], kw["submission_snapshot__submission__team_id"]))))
    assert prize_lineage.lineage_ids(rev2) == [2, 1]  # the corrected award sees the paid one


def test_correction_opens_a_recovery_only_for_a_paid_team_that_lost_the_prize(monkeypatch):
    kept = _award(9, 5, 20)
    paid_kept = SimpleNamespace(pk=1, prize_id=5, award=_award(2, 5, 11), recipient_id=7)
    paid_lost = SimpleNamespace(pk=2, prize_id=5, award=_award(3, 5, 12), recipient_id=8)
    _teams(monkeypatch, {20: 100, 11: 100, 12: 200})

    class _Payouts:
        def filter(self, **kw): return self
        def select_related(self, *a): return self
        def order_by(self, *a): return [paid_kept, paid_lost]

    monkeypatch.setattr(prize_lineage.HackathonPrizePayout, "objects", _Payouts())
    monkeypatch.setattr(prize_lineage.HackathonPrizeOutcome, "objects",
                        _Outcomes())
    opened = []
    monkeypatch.setattr("apps.events.judging.prize_outcomes.open_recovery_row",
                        lambda **kw: opened.append(kw["payout"].pk) or kw["payout"])
    prize_lineage.recoveries_for_correction_locked(event=SimpleNamespace(), actor=None, new_awards=[kept])
    assert opened == [2]


# --- precision -------------------------------------------------------------------------------------

@pytest.mark.parametrize("code, amount, ok", [
    ("inr", "10.50", True), ("inr", "10.505", False), ("jpy", "100", True), ("jpy", "100.5", False),
    ("kwd", "0.005", True), ("usd", "0.005", False),
])
def test_amounts_must_fit_the_currency_minor_unit(monkeypatch, code, amount, ok):
    monkeypatch.setattr("apps.events.judging.options.currency", lambda space: code)
    if ok:
        prize_precision.require_precision("amount", Decimal(amount), object())
    else:
        with pytest.raises(ValidationError):
            prize_precision.require_precision("amount", Decimal(amount), object())


# --- verified claim and maker-checker -------------------------------------------------------------------

class _Claims:
    def __init__(self, claim): self.claim = claim
    def select_related(self, *a): return self
    def filter(self, **kw): return self
    def order_by(self, *a): return self
    def first(self): return self.claim


def _claim(verified_by=None, verified=True):
    return SimpleNamespace(submitted_at=date.today(), cleared_at=None,
                           verified_at=date.today() if verified else None, verified_by_id=verified_by)


def _wire(monkeypatch, claim, finance):
    monkeypatch.setattr(payout_checks, "claims_flow", lambda event: True)
    monkeypatch.setattr(payout_checks.HackathonPrizeClaim, "objects", _Claims(claim))
    monkeypatch.setattr("apps.events.judging.payout_split.lineage_shares",
                        lambda award: SimpleNamespace(filter=lambda **kw: []))
    monkeypatch.setattr(payout_checks, "finance_ids", lambda makerspace_id: set(finance))


EVENT = SimpleNamespace(makerspace_id=1)


def test_an_unverified_or_missing_claim_blocks_the_payout(monkeypatch):
    _wire(monkeypatch, None, {1, 2})
    with pytest.raises(ProgrammeError) as caught:
        payout_checks.require_verified_claim(EVENT, object(), 7, SimpleNamespace(pk=1))
    assert caught.value.detail["code"] == "claim_not_verified"
    _wire(monkeypatch, _claim(verified=False), {1, 2})
    with pytest.raises(ProgrammeError):
        payout_checks.require_verified_claim(EVENT, object(), 7, SimpleNamespace(pk=1))


def test_the_verifier_cannot_record_the_payout_when_a_second_finance_person_exists(monkeypatch):
    _wire(monkeypatch, _claim(verified_by=1), {1, 2})
    with pytest.raises(ProgrammeError) as caught:
        payout_checks.require_verified_claim(EVENT, object(), 7, SimpleNamespace(pk=1))
    assert caught.value.detail["code"] == "same_person_verified"
    payout_checks.require_verified_claim(EVENT, object(), 7, SimpleNamespace(pk=2))  # the second person may


def test_a_single_finance_person_may_do_both(monkeypatch):
    _wire(monkeypatch, _claim(verified_by=1), {1})
    payout_checks.require_verified_claim(EVENT, object(), 7, SimpleNamespace(pk=1))


def test_no_claim_flow_means_no_claim_needed(monkeypatch):
    monkeypatch.setattr(payout_checks, "claims_flow", lambda event: False)
    payout_checks.require_verified_claim(EVENT, object(), 7, SimpleNamespace(pk=1))


# --- inputs ---------------------------------------------------------------------------------------------

def test_a_payout_needs_a_non_blank_reference():
    from apps.events.judging.serializers_l21b import PayoutInput
    base = {"operation_id": "6f0c2d2e-0f4c-4a5b-9c1e-0a1b2c3d4e5f", "expected_version": 0, "award_id": 1,
            "method": "cash", "paid_on": "2026-01-01"}
    assert not PayoutInput(data={**base, "reference": "  "}).is_valid()
    assert not PayoutInput(data=base).is_valid()
    assert PayoutInput(data={**base, "reference": "UTR1"}).is_valid()


def test_a_share_below_a_cent_is_accepted_by_the_input():
    from apps.events.judging.serializers_prize import SplitInput
    data = {"operation_id": "6f0c2d2e-0f4c-4a5b-9c1e-0a1b2c3d4e5f", "expected_version": 0,
            "shares": [{"member_id": 1, "amount": "0.005"}]}
    assert SplitInput(data=data).is_valid()


# --- notices ----------------------------------------------------------------------------------------------

def test_prize_step_notices_are_in_the_catalogue_and_gated_by_the_payout_capability():
    from apps.integrations.notification_catalog import FEATURE_EVENTS
    from apps.integrations.notification_catalog_sources import EVENT_SOURCES
    from apps.integrations.notification_enums import NotificationFeature as F
    for name in ("prize_split_proposed", "prize_claim_verified", "prize_forfeited", "prize_recovery_opened", "prize_fulfilled",
                 "prize_recovery_closed", "prize_claim_reopened"):
        assert name in FEATURE_EVENTS[F.EVENTS]
        assert EVENT_SOURCES[(F.EVENTS, name)] == "events.prize_payouts"


def test_the_payout_notice_names_the_net_amount_with_its_currency():
    from apps.events.judging.payout_notices import _paid_text
    payout = SimpleNamespace(currency="inr", amount=Decimal("10000.00"), tds_amount=Decimal("1000.00"), net_amount=None)
    assert _paid_text(payout) == "INR 9000.00"


def test_unknown_prize_notice_is_refused():
    from apps.events.judging.prize_notices import prize_step_notice
    with pytest.raises(ValueError):
        prize_step_notice(SimpleNamespace(), 1, "nope", 1)


def test_reveal_requires_a_recent_reauthentication(monkeypatch):
    from apps.accounts.reauthentication import RecentAuthenticationRequired
    from apps.events.judging import views_prize
    monkeypatch.setattr(views_prize, "require_full_session", lambda request: None)

    def refuse(request):
        raise RecentAuthenticationRequired()

    monkeypatch.setattr(views_prize, "require_recent_reauth", refuse)
    with pytest.raises(RecentAuthenticationRequired):
        views_prize.PrizeClaimReveal().post(SimpleNamespace(user=SimpleNamespace(pk=1), data={}), 1, 7)


# --- a prize that was paid back (decision 2336, screens-03-r3 F4) -----------------------------------------

class _Outcomes:
    """The recorded facts of one payout, answered as `HackathonPrizeOutcome.objects.filter(...)`."""

    def __init__(self, *kinds): self.kinds = kinds
    def filter(self, *a, **kw): return self
    def order_by(self, *a): return self
    def values_list(self, *a, **kw): return list(self.kinds)
    def exists(self): return self.kinds == ("recovery_opened",)


def _payout_row(**over):
    return SimpleNamespace(**{**dict(
        pk=4, event_id=1, award_id=2, award=SimpleNamespace(prize_name="First"), prize_id=3, prize=None,
        peoples_choice_standing_id=None, peoples_choice_standing=None, recipient_id=7, kind="payout", reverses_id=None,
        amount=Decimal("1000.00"), tds_amount=Decimal("0"), net_amount=None, currency="inr", method="cash",
        reference="R1", paid_on=date(2026, 11, 5), ledger_entry_id=9, ledger_entry=object(), created_at=None,
        replaces_id=None, replaces=None), **over})


def _reversals(monkeypatch, row, *kinds):
    from contextlib import contextmanager
    from unittest.mock import MagicMock
    from apps.events.judging import payouts
    from apps.events.judging.models_prize_money import HackathonPrizeOutcome

    @contextmanager
    def mutation(*args, **kwargs):
        yield SimpleNamespace(pk=1, makerspace=object()), None

    rows = MagicMock()
    rows.select_for_update.return_value.filter.return_value.first.return_value = row
    rows.filter.return_value.exists.return_value = False
    rows.create.side_effect = AssertionError("a paid-back payout was reversed")
    monkeypatch.setattr(payouts.HackathonPrizePayout, "objects", rows)
    monkeypatch.setattr(HackathonPrizeOutcome, "objects", _Outcomes(*kinds))
    monkeypatch.setattr(payouts, "mutation", mutation)
    monkeypatch.setattr(payouts, "require_recorder", lambda *a: None)
    monkeypatch.setattr(payouts, "command", lambda *a, run, **kw: run())
    monkeypatch.setattr("apps.payments.ledger_api.void", lambda *a: None)
    return payouts


@pytest.mark.parametrize("kinds, code", [
    (("recovery_opened",), "recovery_open"), (("recovery_opened", "recovery_repaid"), "recovery_repaid")])
def test_a_payout_with_an_open_or_repaid_recovery_is_neither_reversed_nor_offered(monkeypatch, kinds, code):
    from uuid import uuid4
    row = _payout_row()
    payouts = _reversals(monkeypatch, row, *kinds)
    with pytest.raises(ProgrammeError) as refused:
        payouts.reverse_payout(1, 4, actor=None, data={
            "operation_id": str(uuid4()), "expected_version": 0, "reason": "Paid twice"})
    assert refused.value.detail["code"] == code
    shown = payouts.projection(row)
    assert shown["allowed_actions"] == [] and shown["state"] in ("recovery_open", "repaid")


def test_a_waived_recovery_leaves_the_payout_as_it_was(monkeypatch):
    payouts = _reversals(monkeypatch, _payout_row(), "recovery_opened", "recovery_waived")
    shown = payouts.projection(_payout_row())
    assert (shown["state"], shown["allowed_actions"]) == ("paid", ["reverse"])


@pytest.mark.parametrize("kinds, state, opens_again", [
    ((), None, True),
    (("recovery_opened",), "open", False),
    (("recovery_opened", "reinstated"), "reinstated", True),
    (("recovery_opened", "reinstated", "recovery_opened"), "open", False),
    (("recovery_opened", "reinstated", "recovery_opened", "recovery_waived"), "waived", False),
    (("recovery_opened", "recovery_repaid", "reinstated"), "repaid", False),
])
def test_a_payout_is_recovered_again_only_after_the_team_was_reinstated(monkeypatch, kinds, state, opens_again):
    """screens-03-r4 F2: a debt closed by reinstating does not hide the next one; one that staff waived stays closed."""
    payouts = _reversals(monkeypatch, _payout_row(), *kinds)
    assert prize_lineage.recovery_of(_payout_row()) == state
    assert prize_lineage.may_open_recovery(_payout_row()) is opens_again
    assert payouts.projection(_payout_row())["allowed_actions"] == (
        [] if state in ("open", "repaid") else ["reverse"])


def test_a_second_payout_names_the_one_it_replaces(monkeypatch):
    payouts = _reversals(monkeypatch, _payout_row())
    shown = payouts.projection(_payout_row(pk=6, replaces_id=4, replaces=_payout_row()))
    assert (shown["replaces_id"], shown["replaces_paid_on"]) == (4, date(2026, 11, 5))


def test_a_payout_that_was_paid_back_no_longer_settles_the_prize():
    from apps.events.judging.models_payouts import HackathonPrizePayout
    held = str(prize_lineage.standing(HackathonPrizePayout.objects.filter(award_id=2)).query)
    assert "NOT (EXISTS" in held or "NOT EXISTS" in held
    assert "recovery_repaid" in held and "recovery_waived" not in held
