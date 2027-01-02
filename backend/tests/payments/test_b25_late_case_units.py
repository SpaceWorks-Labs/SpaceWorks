"""backend-B25-r5 F1: the late branch of the real `settle_refund` closes the released case. No database."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.payments import refund_dispatch_lookup, services_refund_cases, services_refunds
from apps.payments.models import Payment, Refund, RefundCase


def test_a_released_case_is_closed_by_the_late_refund(monkeypatch):
    refund = SimpleNamespace(pk=3, payment_id=7, payment=SimpleNamespace(makerspace_id=1, makerspace=None, pk=7),
                             external_refund_id=None, status=Refund.Status.FAILED, amount=40, currency="usd",
                             save=Mock())
    case = SimpleNamespace(pk=9, status=RefundCase.Status.APPROVAL_FAILED, save=Mock())
    rows = MagicMock()
    rows.select_for_update.return_value.select_related.return_value.get.return_value = refund
    monkeypatch.setattr(Refund, "objects", rows)
    monkeypatch.setattr(Payment, "objects", MagicMock())
    monkeypatch.setattr(services_refunds.transaction, "atomic", nullcontext)
    monkeypatch.setattr(services_refunds, "lock_makerspace", create_autospec(services_refunds.lock_makerspace))
    monkeypatch.setattr(services_refunds.audit, "record", Mock())
    monkeypatch.setattr(services_refunds, "flag_duplicate_refund", Mock())
    monkeypatch.setattr(services_refund_cases, "approved_cases_for_refund", lambda _pk: [])
    monkeypatch.setattr(services_refund_cases, "released_cases_for_refund", lambda _pk: [case])
    monkeypatch.setattr(services_refund_cases, "record_case", Mock())
    monkeypatch.setattr(services_refund_cases, "void_exhausted_cases", Mock())
    monkeypatch.setattr(services_refund_cases, "_active", lambda _payment: None)
    notified = Mock()
    monkeypatch.setattr(services_refund_cases, "notify_approved", notified)
    monkeypatch.setattr("apps.payments.documents.issue_credit_note", Mock())
    monkeypatch.setattr("apps.payments.notifications.notify_payment", Mock())

    services_refunds.settle_refund(refund, external_refund_id="re_1", status=Refund.Status.SUCCEEDED, actor=None)

    assert case.status == RefundCase.Status.APPROVED
    notified.assert_called_once_with([case])


@pytest.mark.parametrize(("released_from", "approved", "flagged", "waiting"), [
    ([9], [(9, 3), (9, 4)], {"case_id": 9}, None),  # the same case paid again, with another amount
    ([9], [(9, 3), (8, 4)], None, None),  # another ticket's case: both refunds are right
    ([9], [(9, 3), (9, 4)], {"case_id": 9, "open_case_id": 12}, 12),  # and a rest case still asks for it
])
def test_the_flag_follows_the_case_not_the_amount(monkeypatch, released_from, approved, flagged, waiting):
    payment = SimpleNamespace(pk=7, makerspace=None, makerspace_id=1)
    refund = SimpleNamespace(pk=3, payment=payment, capture_payment_key="", amount=40, currency="usd",
                             last_sent_at="2026-01-01")
    refunds, cases, audit_rows, record, named = MagicMock(), MagicMock(), MagicMock(), Mock(), Mock()

    def later(condition):
        theirs = condition.children[0][1]
        found = MagicMock()
        found.first.return_value = SimpleNamespace(pk=4) if 4 in theirs else None
        return found

    refunds.filter.return_value.exclude.return_value.order_by.return_value.filter.side_effect = later
    cases.filter.return_value.order_by.return_value.first.return_value = SimpleNamespace(pk=9, refund_id=4)
    cases.filter.return_value.values_list.return_value.first.return_value = waiting
    audit_rows.filter.return_value.values_list.return_value = [
        {"case_id": case_id, "refund_id": refund_id} for case_id, refund_id in approved]
    monkeypatch.setattr(Refund, "objects", refunds)
    monkeypatch.setattr(RefundCase, "objects", cases)
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, payment, capture=None: 80))
    monkeypatch.setattr(refund_dispatch_lookup.AuditLog, "objects", audit_rows)
    monkeypatch.setattr(refund_dispatch_lookup.audit, "record", record)
    monkeypatch.setattr(services_refund_cases, "release_rows",
                        lambda _refund: [({"case_id": pk}, None) for pk in released_from])
    monkeypatch.setattr("apps.payments.refund_places.name_from_case", named)
    monkeypatch.setattr("apps.payments.refund_policy.refund_principal", lambda *_: 100)

    told = Mock()
    monkeypatch.setattr("apps.payments.notifications_l5.notify_refund_needs_check", told)

    refund_dispatch_lookup.flag_duplicate_refund(refund, actor=None)


    if flagged is None:
        record.assert_not_called()
        told.assert_not_called()
    else:
        told.assert_called_once_with(payment, "duplicate:3")  # finance staff hear of it, once per refund
        meta = record.call_args.kwargs["meta"]
        assert {key: meta[key] for key in meta if key.endswith("case_id")} == flagged
        named.assert_called_once()
        # A refund of the same case counts however old: two released ones can both arrive.
        assert all("created_at__gt" not in call.kwargs for call in refunds.filter.call_args_list)


def test_the_staff_notice_of_a_double_refund_says_it_was_paid_twice(monkeypatch):
    from apps.payments import notifications_l5

    monkeypatch.setattr(notifications_l5, "template", lambda _space, _stream, _audience, _event, values, link="": values)
    monkeypatch.setattr(notifications_l5, "staff_link", lambda *_: "")
    queued = Mock()
    monkeypatch.setattr(notifications_l5, "fanout", queued)
    monkeypatch.setattr(notifications_l5, "revision", lambda *parts: "|".join(str(part) for part in parts))
    space = SimpleNamespace(name="Space", pk=1)
    payment = SimpleNamespace(pk=7, status="paid", makerspace=space, member=None)

    notifications_l5.notify_refund_needs_check.__wrapped__(payment, "duplicate:3")

    sent = queued.call_args.kwargs
    assert sent["staff"] is True and sent["owner"] is None
    assert sent["context"]["duplicate"] is True
    assert "paid twice" in sent["staff_body"]["subject"].status
