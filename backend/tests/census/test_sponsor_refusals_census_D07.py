"""D07: every sponsor money route refuses before it reads or writes. No database: a handler that lost its check goes on
to a query, which is not the refusal asked for here, so the case fails."""
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.admin_api import permissions
from apps.makerspaces import servability
from apps.payments.donations import gates, views_sponsor_logo as logo, views_sponsors as views

READS = [(views.SponsorDetailView, "get"), (views.ChargeListView, "get"), (views.ChargeEventOptionsView, "get"),
         (views.EventLinkListView, "get")]
WRITES = [(views.SponsorDetailView, "patch"), (views.SponsorArchiveView, "post"), (views.TierDetailView, "patch"),
          (views.PerkFulfilView, "post"), (views.ChargeListView, "post"), (views.ChargeReturnView, "post"),
          (views.EventLinkListView, "post"), (views.EventLinkDetailView, "delete"), (logo.SponsorLogoView, "post"),
          (logo.SponsorLogoView, "put"), (logo.SponsorLogoView, "delete")]
NAME = [f"{view.__name__}-{method}" for view, method in READS + WRITES]


def _deny(actor, makerspace_id, **kwargs):
    raise PermissionDenied()


def _call(monkeypatch, view, method, held):
    monkeypatch.setattr(gates.rbac, "scope_by_visibility_or_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(servability, "servable_queryset", lambda rows=None, **_more: NS(first=lambda: NS(pk=7)))
    monkeypatch.setattr(gates.rbac, "can", lambda actor, action, space: action in held)
    monkeypatch.setattr(permissions, "deny_local", _deny)
    monkeypatch.setattr(gates, "require_feature", lambda *args: None)
    handler = getattr(view, method)
    handler = getattr(handler, "__wrapped__", handler)  # the logo writes open a transaction around the check
    handler(view(), NS(user=NS(pk=1), data={}, query_params={}), makerspace_id=7, pk=1)


@pytest.mark.parametrize("view,method", READS + WRITES, ids=NAME)
def test_staff_without_a_fundraising_right_are_refused(monkeypatch, view, method):
    with pytest.raises(PermissionDenied):
        _call(monkeypatch, view, method, set())


@pytest.mark.parametrize("view,method", WRITES, ids=NAME[len(READS):])
def test_a_reader_of_finance_changes_no_sponsor(monkeypatch, view, method):
    with pytest.raises(PermissionDenied) as refused:
        _call(monkeypatch, view, method, {rbac.Action.VIEW_FINANCE})
    assert refused.value.detail["code"] == "record_payment_required"
