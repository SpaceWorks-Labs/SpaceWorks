"""A reversed decision takes its refund back, also when it joined a member's request. No database."""
from unittest.mock import create_autospec
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from apps.events import programme_charges
from apps.payments import reconciliation, services_refund_cases, services_refund_partial
from apps.payments.models import RefundCase
from tests.backup.test_space_restore_refunds import Table

PAYMENT = NS(pk=4, makerspace_id=1, makerspace=NS(pk=1), amount=Decimal("10.00"), currency="usd", status="paid_offline")


def _case(status="open", *, kind="request", reason="member_request", joined=()):
    return NS(pk=1, payment=PAYMENT, status=status, kind=kind, reason_code=reason, separate_capture=False,
              due_amount=Decimal("0"), policy_snapshot={"shares": [{"reason_code": why} for why in joined]} if joined else {},
              decided_at=None, save=Mock())


@pytest.fixture
def cases(monkeypatch):
    rows = Table()
    monkeypatch.setattr(RefundCase, "objects", rows)
    for module in (services_refund_cases, services_refund_partial):
        monkeypatch.setattr(module, "_lock_payment", create_autospec(module._lock_payment, side_effect=lambda *_a, **_k: PAYMENT))
        monkeypatch.setattr(module, "record_case", Mock())
        monkeypatch.setattr(module, "_notify", Mock())
        monkeypatch.setattr(module, "refundable_balance", lambda _payment: Decimal("10.00"))
    monkeypatch.setattr(services_refund_cases, "lock_makerspaces", create_autospec(services_refund_cases.lock_makerspaces))
    monkeypatch.setattr(services_refund_partial, "add_due_share", services_refund_partial.add_due_share.__wrapped__)
    monkeypatch.setattr(reconciliation, "cancel_pending", lambda **_named: PAYMENT)
    monkeypatch.setattr(programme_charges, "record", Mock())
    monkeypatch.setattr(services_refund_cases.timezone, "now", lambda: datetime(2026, 12, 26, tzinfo=timezone.utc))
    return rows


def _close(reason):
    return programme_charges.close_charge.__wrapped__(
        event=NS(pk=2, makerspace=NS(pk=1)), subject_type="submission_fee", subject_id=3, actor=None,
        reason_code=reason, audit_action="event.submission.fee_closed")


def _reverse(reason):
    return services_refund_cases.void_reversed_due_case.__wrapped__(
        PAYMENT, reason_code=reason, actor=None, reason="project_promoted")


@pytest.mark.parametrize("reason", ["not_shortlisted", "team_rejected", "registration_cancelled",
                                    "submission_disqualified"])
def test_a_refund_that_joined_the_members_request_ends_with_the_decision(cases, reason):
    cases.append(_case())
    case = _close(reason)
    assert (case.kind, case.due_amount) == ("due", Decimal("10.00")), "what the space owes is not theirs to withdraw"
    assert _close(reason) is None, "closing twice adds nothing"
    assert _reverse(reason) is case and case.status == "void"


@pytest.mark.parametrize("reason", ["not_shortlisted", "team_rejected"])
def test_a_request_that_a_decision_joined_earlier_ends_too(cases, reason):
    cases.append(_case(joined=[reason]))
    assert _reverse(reason) is cases[0] and cases[0].status == "void"


def test_a_plain_request_and_another_reason_are_left_alone(cases):
    cases.extend([_case(), _case("declined", joined=["not_shortlisted"])])
    assert _reverse("not_shortlisted") is None
    cases[:] = [_case(kind="due", joined=["event_cancelled"])]
    assert _reverse("not_shortlisted") is None and cases[0].status == "open"


@pytest.mark.parametrize("rows, owed", [
    ([], False), ([("open", "request", ())], False), ([("void", "due", ("not_shortlisted",))], False),
    ([("open", "due", ("not_shortlisted",))], True),
    ([("void", "due", ("not_shortlisted",)), ("open", "request", ("not_shortlisted",))], True),
    ([("void", "due", ("not_shortlisted",)), ("declined", "request", ("not_shortlisted",))], True),
    ([("approval_failed", "request", ("provider_refund_failed",))], False),
])
def test_a_charge_is_put_before_staff_once_also_after_a_reversal(cases, rows, owed):
    """The one due case per charge is used up by the voided one, so the next is stored as a request."""
    cases.extend(_case(status, kind=kind, joined=joined) for status, kind, joined in rows)
    assert programme_charges._has_due_case(PAYMENT) is owed


@pytest.mark.parametrize("opened, shares, due, left, reason", [
    ("price_drop", [("price_drop", 3), ("team_rejected", 7)], 10, 3, "price_drop"),
    ("team_rejected", [("team_rejected", 7), ("price_drop", 3)], 10, 3, "price_drop"),
    ("team_rejected", [("price_drop", 3)], 10, 3, "price_drop"),  # opened by the policy, without a share of its own
    ("provider_refund_failed", [("team_rejected", 7)], 10, 3, "provider_refund_failed"),
])
def test_other_money_in_the_case_stays_owed(cases, opened, shares, due, left, reason):
    case = _case(kind="due", reason=opened)
    case.due_amount = Decimal(due)
    case.policy_snapshot = {"shares": [{"reason_code": why, "share": str(amount)} for why, amount in shares]}
    cases.append(case)
    assert _reverse("team_rejected") is case
    assert (case.status, case.due_amount, case.reason_code) == ("open", Decimal(left), reason)
    assert all(share["reason_code"] != "team_rejected" for share in case.policy_snapshot["shares"])


def test_a_charge_with_nothing_left_gets_no_case_but_its_closing_is_recorded(cases, monkeypatch):
    """A refund on its way may still fail; `refund_reversal` then needs to know that the charge was closed."""
    monkeypatch.setattr(services_refund_partial, "refundable_balance", lambda _payment: Decimal("0"))
    assert _close("event_cancelled") is None
    assert not cases
    programme_charges.record.assert_called_once()
    assert programme_charges.record.call_args.kwargs["meta"]["refund_case_id"] is None
