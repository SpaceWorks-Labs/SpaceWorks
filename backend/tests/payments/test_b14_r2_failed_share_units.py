"""B14 r2 F2 without a database: a failed refund that joins another open case adds its amount."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.payments import refund_policy, refund_reversal, services_refund_cases


@pytest.mark.parametrize("due, balance, expected", [("0", "10", "4.00"), ("3", "10", "7.00"), ("3", "5", "5.00")])
def test_the_joined_case_owes_the_failed_amount_up_to_the_balance(monkeypatch, due, balance, expected):
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda payment, **_more: Decimal(balance))
    case = SimpleNamespace(due_amount=Decimal(due), policy_snapshot=None, save=Mock())
    failed = SimpleNamespace(amount=Decimal("4.00"), amends_id=3)
    monkeypatch.setattr(services_refund_cases, "record_case", Mock())
    refund_reversal._add_failed_amount(SimpleNamespace(currency="inr"), case, failed, None)
    assert case.due_amount == Decimal(expected)
    assert case.policy_snapshot["shares"][-1]["share"] == "4.00"
