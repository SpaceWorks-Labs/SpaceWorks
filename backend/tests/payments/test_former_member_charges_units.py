"""Decision 2382 without a database: who is admitted, which rows count, and what stays closed."""
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
from django.db.models import OuterRef
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.makerspaces import member_usage_views
from apps.payments import admission_access, member_access, member_scope, views_refund_member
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


def test_somebody_who_is_no_former_member_keeps_every_row(monkeypatch):
    _former(monkeypatch, False)
    monkeypatch.setattr(admission_access, "Payment", MagicMock())
    rows = object()
    assert admission_access.without_closed_applications(rows, USER, 7) is rows


def test_closed_space_discovery_drops_unpaid_applications_only():
    user = Payment._meta.get_field("member").related_model(pk=4)
    sql = str(admission_access.without_closed_applications(
        Payment.objects.filter(member=4), user, OuterRef("makerspace_id")).query)
    assert "NOT (" in sql and "membership_request" in sql and "pending" in sql
    assert '"status" = active' in sql  # the memberships that are over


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
