"""Decision 2382 without a database: who is admitted, which rows count, and what stays closed."""
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
from django.db.models import OuterRef
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.events.judging import deposits
from apps.makerspaces import member_usage_views
from apps.payments import admission_access, checkout_subject, debits, member_access, member_scope, views_refund_member
from apps.payments.models import Payment
from apps.payments.serializers import MemberPaymentSerializer

USER = NS(pk=4, is_authenticated=True, is_active=True)


@pytest.fixture
def rows(monkeypatch):
    found = MagicMock()
    monkeypatch.setattr(member_access, "member_payment_actor", lambda *_: None)  # no active membership
    monkeypatch.setattr(member_scope, "member_payment_queryset", lambda *_: found)
    return found


@pytest.mark.parametrize("owns", [True, False])
def test_an_own_charge_admits_somebody_without_an_active_membership(rows, owns):
    rows.exists.return_value = owns
    assert member_access.member_may_see_own_charges(USER, 7) is owns


def test_a_deactivated_account_is_refused_before_its_charges_are_read(rows):
    assert member_access.member_may_see_own_charges(NS(pk=4, is_authenticated=True, is_active=False), 7) is False
    rows.exists.assert_not_called()


def _former(monkeypatch, former):
    memberships = MagicMock()
    memberships.objects.filter.return_value.exclude.return_value.filter.return_value.exists.return_value = former
    monkeypatch.setattr(admission_access, "MakerspaceMembership", memberships)


def _archived_list(monkeypatch):
    """The charges the list of closed spaces reads for one person, as SQL."""
    from apps.accounts import staff_identity

    monkeypatch.setattr(staff_identity, "actor_ids_for", lambda _user: [4])
    monkeypatch.setattr(member_scope, "reach_payment_hosts", lambda *_a, **_k: None)
    user = Payment._meta.get_field("member").related_model(pk=4)
    rows = member_scope.member_payment_queryset(user, OuterRef("makerspace_id"))
    return str(Payment.objects.filter(pk__in=rows.values("pk")).query)


def test_somebody_who_is_no_former_member_keeps_every_row(monkeypatch):
    _former(monkeypatch, False)
    monkeypatch.setattr(admission_access, "Payment", MagicMock())
    rows = object()
    assert admission_access.without_closed_charges(rows, USER, 7) is rows


def test_unpaid_charges_that_can_buy_nothing_are_left_out_of_a_former_members_list(monkeypatch):
    sql = _archived_list(monkeypatch)
    assert "NOT (" in sql and "membership_request" in sql and "pending" in sql
    assert '"status" = active' in sql  # the memberships that are over
    assert "membership_term" in sql and "revoked" in sql  # a renewal that opens no term any more
    assert "submitted" in sql  # but not what staff are still checking


@pytest.mark.parametrize("kind", ["membership_term", "membership_term_start", "makerspace_membership", "membership_request"])
def test_no_way_to_pay_takes_money_for_a_membership_that_is_over(monkeypatch, kind):
    monkeypatch.setattr(debits, "pending", lambda _payment: False)
    monkeypatch.setattr(checkout_subject, "_cancelled_subjects", lambda *_: None)
    over = Mock()
    over.filter.return_value.values_list.return_value = [9]
    monkeypatch.setattr(Payment, "objects", over)
    charge = NS(pk=9, makerspace_id=7, subject_type=kind, subject_id=3, status="pending")
    with pytest.raises(checkout_subject.PaymentSubjectCancelled) as refused:
        checkout_subject.require_payable_subject(charge)
    assert refused.value.status_code == 409
    assert checkout_subject.cancelled_pending_payment_ids([charge]) == {9}


def test_a_loan_debt_is_never_asked_about_a_membership(monkeypatch):
    monkeypatch.setattr(Payment, "objects", Mock(filter=Mock(side_effect=AssertionError("asked"))))
    checkout_subject.require_payable_subject(
        NS(pk=9, makerspace_id=7, subject_type="loan_late_fee", subject_id=3, status="pending"))


def test_a_declined_request_that_carries_our_own_decision_decides_the_deposit():
    sql = str(deposits._decisions().query)
    assert "deposit_returned" in sql and "declined" in sql


def test_the_usage_page_gives_a_former_member_their_money_and_no_charts(monkeypatch):
    monkeypatch.setattr(member_usage_views, "get_object_or_404", lambda *_a, **_k: NS(pk=7))
    monkeypatch.setattr(member_usage_views, "servable_queryset", Mock())
    monkeypatch.setattr(member_usage_views, "active_membership", lambda *_: None)
    monkeypatch.setattr(member_usage_views, "member_may_see_own_charges", lambda *_: True)
    monkeypatch.setattr(member_usage_views, "member_usage", Mock(side_effect=AssertionError("member data")))
    empty = {"paid_by_currency": {}, "outstanding_by_currency": {"usd": "9"}, "totals": {}}
    monkeypatch.setattr(member_usage_views, "payment_usage", lambda *_: empty)
    monkeypatch.setattr(member_usage_views, "MemberUsageSerializer", lambda data: NS(data=data))
    request = APIRequestFactory().get("/")
    force_authenticate(request, user=USER)
    response = member_usage_views.MemberUsageView.as_view()(request, makerspace_id=7)
    assert response.status_code == 200
    assert response.data == {"usage_available": False, "payments": empty}


def test_a_former_member_asks_the_space_about_a_refund(monkeypatch):
    monkeypatch.setattr(views_refund_member, "member_may_see_own_charges", lambda *_: True)
    monkeypatch.setattr(views_refund_member, "former_member", lambda *_: True)
    opened = Mock()
    monkeypatch.setattr(views_refund_member, "request_refund", opened)
    with pytest.raises(PermissionDenied):
        views_refund_member.MemberRefundRequestView().post(NS(user=USER, data={"reason": "please"}), 7, 9)
    opened.assert_not_called()
    paid = NS(status=Payment.Status.PAID_ONLINE)
    assert MemberPaymentSerializer(context={"former_member": True}).get_refund_requestable(paid) is False
