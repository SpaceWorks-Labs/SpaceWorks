"""unit-scope-wider-1 F5: prize payments of other units are not shown to staff of one unit."""
from types import SimpleNamespace

import pytest

from apps.events.judging import prize_access

ACTOR = SimpleNamespace(pk=1)


@pytest.fixture
def north(monkeypatch):
    """The actor's unit holds person 20 only."""
    monkeypatch.setattr(prize_access, "allowed_payees", lambda actor, space: {20})
    monkeypatch.setattr(prize_access, "snapshot_payees", lambda pk: {1: [20], 2: [30], 3: [20, 30]}[pk])


def test_whether_another_units_team_was_paid_is_not_said(north):
    rows = [{"snapshot_id": pk, "paid": True} for pk in (1, 2, 3)]
    assert [row["paid"] for row in prize_access.hide_outside_payments(rows, ACTOR, 9)] == [True, None, True]


def test_payable_awards_hold_only_the_units_people_and_shares(north):
    def award(pk, *members):
        return {"id": pk, "members": [{"member_id": who} for who in members],
                "shares": [{"member_id": who, "amount": 5} for who in members]}
    rows = prize_access.unit_awards([award(1, 20), award(2, 30), award(3, 20, 30)], ACTOR, 9)
    assert [(row["id"], [share["member_id"] for share in row["shares"]]) for row in rows] == [(1, [20]), (3, [20])]


def test_unlimited_staff_see_every_payment(monkeypatch):
    monkeypatch.setattr(prize_access, "allowed_payees", lambda actor, space: None)
    rows = [{"snapshot_id": 2, "paid": True}]
    assert prize_access.hide_outside_payments(rows, ACTOR, 9) == [{"snapshot_id": 2, "paid": True}]
    assert prize_access.unit_awards(rows, ACTOR, 9) is rows
