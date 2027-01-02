"""Decision 2412 without a database: a charge nobody can pay any more is not counted as owed."""
from unittest.mock import MagicMock

from apps.makerspaces import membership_plan_promise
from apps.payments import debits, outstanding
from apps.payments.models import Payment

Subject = Payment.SubjectType


def _candidates(monkeypatch, rows, *, lapsed=(), bank=()):
    """What the one query returns, `(pk, space, subject type, subject id, closed by the database)`."""
    queryset = MagicMock()
    chain = queryset.filter.return_value.filter.return_value.exclude.return_value.annotate.return_value
    chain.order_by.return_value.values_list.return_value = rows
    applications = MagicMock()
    applications.filter.return_value.values_list.return_value = list(lapsed)
    monkeypatch.setattr(membership_plan_promise, "lapsed_admissions", lambda _space: applications)
    monkeypatch.setattr(debits, "pending_ids", lambda _space: list(bank))
    return queryset


def test_closed_subjects_and_lapsed_applications_are_named_but_money_on_its_way_is_not(monkeypatch):
    rows = [(1, 7, Subject.BOOKING, 10, True), (2, 7, Subject.MEMBERSHIP_REQUEST, 20, False),
            (3, 7, Subject.MEMBERSHIP_REQUEST, 21, False), (4, 7, Subject.EVENT_REGISTRATION, 30, True)]
    queryset = _candidates(monkeypatch, rows, lapsed=[20], bank=[4])
    assert outstanding.uncollectable_ids(queryset) == {1, 2}


def test_nothing_is_taken_away_when_nothing_is_dead(monkeypatch):
    queryset = _candidates(monkeypatch, [])
    assert outstanding.collectable(queryset) is queryset
    queryset.exclude.assert_not_called()


def test_the_query_knows_every_closed_subject_and_all_money_on_its_way():
    sql = str(Payment.objects.filter(outstanding._closed()).exclude(outstanding._money_under_way()).query)
    for part in ("cancelled", "rejected", "waitlisted", "revoked", "payments_paymentclaim",
                 "payments_settlementconfirmation", "payments_paymentcaptureflag"):
        assert part in sql, part
    assert "loan_damage" not in sql and "loan_deposit" not in sql


def test_only_a_list_of_what_is_to_pay_leaves_rows_out(monkeypatch):
    monkeypatch.setattr(outstanding, "collectable", lambda _rows: "left out")
    assert outstanding.to_collect("all", None) == "all"
    assert outstanding.to_collect("all", Payment.Status.WAIVED) == "all"
    assert outstanding.to_collect("all", Payment.Status.PENDING) == "left out"
    assert outstanding.to_collect("all", None, "overdue") == "left out"


def test_a_closed_application_is_dead_without_waiting_for_its_time_to_pay():
    sql = str(Payment.objects.filter(outstanding._closed()).query)
    for state in ("expired", "canceled", "revoked"):
        assert state in sql, state


def test_the_members_own_totals_use_the_same_rule_as_the_finance_totals(monkeypatch):
    """`collectable` gets the unfiltered rows, so a charge with an open claim is counted in both."""
    from types import SimpleNamespace

    from apps.makerspaces import member_dashboard_service, member_usage_service
    from apps.payments import member_scope

    rows, given = MagicMock(), []
    monkeypatch.setattr(member_scope, "member_payment_queryset", lambda *_: rows)
    monkeypatch.setattr(outstanding, "collectable", lambda queryset: given.append(queryset) or MagicMock())
    monkeypatch.setattr(member_dashboard_service, "_dues_currency", lambda _space: "inr")
    member_dashboard_service.membership_dues(MagicMock(plan=None))
    member_usage_service.payment_usage(SimpleNamespace(pk=1), MagicMock())
    assert given == [rows, rows.exclude.return_value]
