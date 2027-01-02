"""backend-B25-r9 L2: a refund of everything closed the waiting case and then failed: the case comes back."""
from unittest.mock import create_autospec
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.payments import notifications_refund_cases, refund_policy, refund_reversal, services_refund_cases
from apps.payments.models import RefundCase


def _world(monkeypatch, *, case, balance=200, active=None, closed=(7,)):
    told, kept = [], []
    asked = {}
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda _payment, **_more: D(balance))
    monkeypatch.setattr(services_refund_cases, "_active", lambda _payment: active)
    monkeypatch.setattr(services_refund_cases, "record_case", lambda _actor, action, row, **meta: kept.append((action, meta)))
    monkeypatch.setattr(notifications_refund_cases, "notify_refund_case", lambda row, event: told.append(event))
    monkeypatch.setattr(refund_reversal.AuditLog, "objects", NS(filter=lambda **kw: asked.update(kw) or NS(
        values_list=lambda *_a, **_k: list(closed))))
    monkeypatch.setattr(RefundCase, "objects", NS(select_for_update=lambda **_: NS(filter=lambda **kw: NS(
        first=lambda: case if case.pk in kw["pk__in"] and case.status == kw["status"] else None))))
    refund = NS(pk=31, capture_payment_key="", payment=NS(pk=1, makerspace_id=1))
    return refund, told, kept, asked


def _case(**more):
    return NS(**{"pk": 7, "status": "void", "refund_id": None, "due_amount": D(100), "decided_at": "then",
                 "reason_code": "registration_cancelled", "save": lambda **_: None, **more})


@pytest.mark.parametrize(("refund_id", "status"), [(None, "open"), (12, "approval_failed")])
def test_the_case_is_open_again_and_staff_are_told(monkeypatch, refund_id, status):
    case = _case(refund_id=refund_id)
    refund, told, kept, asked = _world(monkeypatch, case=case)

    assert refund_reversal.reopen_voided_cases(refund, actor=None) == [case]

    assert (case.status, case.decided_at) == (status, None)
    assert told == ["refund_due_opened"]
    assert kept[0][0] == "payment.refund_case_opened" and kept[0][1]["refund_id"] == 31
    assert (asked["action"], asked["meta__refund_id"]) == ("payment.refund_case_voided", 31)


@pytest.mark.parametrize("change", [
    {"balance": 0}, {"active": object()}, {"closed": ()}, {"case": _case(status="declined")}])
def test_nothing_reopens_without_money_or_beside_another_case(monkeypatch, change):
    case = change.pop("case", None) or _case()
    refund, told, _kept, _asked = _world(monkeypatch, case=case, **change)
    before = case.status

    assert refund_reversal.reopen_voided_cases(refund, actor=None) == []
    assert (case.status, told) == (before, [])


def test_the_closed_case_keeps_which_refund_closed_it(monkeypatch):
    case, kept = _case(status="open"), []
    monkeypatch.setattr(services_refund_cases, "refundable_balance", lambda _payment: D(0))
    monkeypatch.setattr(services_refund_cases, "lock_makerspaces", create_autospec(services_refund_cases.lock_makerspaces, return_value=None))
    monkeypatch.setattr(services_refund_cases, "record_case", lambda _actor, action, _row, **meta: kept.append((action, meta)))
    monkeypatch.setattr(RefundCase, "objects", NS(select_for_update=lambda **_: NS(filter=lambda **_k: [case])))

    services_refund_cases.void_exhausted_cases(NS(makerspace_id=1), actor=None, refund=NS(pk=31))

    assert kept == [("payment.refund_case_voided", {"reason": "balance_exhausted", "refund_id": 31})]
