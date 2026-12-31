"""Routes with a tie or an offer of their own follow the shared answer rule. No database."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from django.db.models import QuerySet
from rest_framework.exceptions import NotFound

from apps.accounts.models import User
from apps.card_designs.wallet.views_guest import GuestPassWalletView
from apps.events import views_ticketing_orders
from apps.events.certificates.owner_queries import require_member_space
from apps.events.models import Event, EventSeries
from apps.events.views_event_history import MemberEventHistoryView
from apps.hardware_requests import loan_depth_views, public_lending
from apps.hardware_requests.member_history_views import MemberBorrowingHistoryView
from apps.machines.views_supervised import SupervisedSessionListView
from apps.maintenance.incidents.views import MemberIncidentView
from apps.makerspaces import space_relation, space_relation_rows
from apps.makerspaces.models import Makerspace
from apps.makerspaces.views_member_referrals import MemberReferralView
from apps.payments.donations import views_member


class Reached(Exception):
    """The space was looked up."""


def _user():
    return User(pk=5, username="pat", is_active=True, access_status="active")


@pytest.fixture
def rows(monkeypatch):
    """Nobody has a shared tie; `own` says whether a route's own rows exist, `space` what a live lookup finds."""
    state = SimpleNamespace(own=False, space=None)
    monkeypatch.setattr(space_relation, "has_to_do_with", lambda *args: False)
    monkeypatch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {user.pk})
    monkeypatch.setattr(QuerySet, "exists", lambda self: state.own)
    monkeypatch.setattr(QuerySet, "first", lambda self: state.space)
    monkeypatch.setattr(QuerySet, "get", MagicMock(side_effect=Reached))
    return state


def _request(user, **data):
    return SimpleNamespace(user=user, data=data, query_params={}, build_absolute_uri=lambda path: path)


def _history(user):
    view = MemberBorrowingHistoryView()
    view.request, view.kwargs = _request(user), {"makerspace_id": 7}
    return view.get_queryset()


def _shop(user):
    view = views_ticketing_orders.MemberOrderView()
    view.request = _request(user)
    return view.event(7, 1)


CALLS = {
    "incidents": lambda user: MemberIncidentView().get(_request(user), 7),
    "incident report": lambda user: MemberIncidentView().post(_request(user, title=5), 7),
    "supervised sessions": lambda user: SupervisedSessionListView().get(_request(user), 7),
    "event history": lambda user: MemberEventHistoryView().get(_request(user), 7),
    "borrowing history": _history,
    "waiting list": lambda user: loan_depth_views._member_space(_request(user), 7),
    "ticket shop": _shop,
}
SHARED_TIES_ONLY = {
    "referral": lambda user: MemberReferralView().post(_request(user), 7),
    "guest pass wallet": lambda user: GuestPassWalletView().post(_request(user), 7, 1, "google"),
}


@pytest.mark.parametrize("name", [*CALLS, *SHARED_TIES_ONLY])
def test_a_stranger_gets_not_found_before_the_space_is_looked_up(rows, name):
    with pytest.raises(NotFound) as refused:
        {**CALLS, **SHARED_TIES_ONLY}[name](_user())
    assert refused.value.detail == NotFound().detail


@pytest.mark.parametrize("name", CALLS)
def test_an_own_row_of_the_route_is_enough(rows, name):
    rows.own = True
    with pytest.raises(Reached):
        CALLS[name](_user())


def test_own_certificates_and_signatures_are_ties(rows, monkeypatch):
    monkeypatch.setattr("apps.events.judging.boundary.active_member", lambda actor: None)
    with pytest.raises(NotFound):
        require_member_space(_user(), 7)
    rows.own, rows.space = True, Makerspace(pk=7, enabled_modules=["events"])
    assert require_member_space(_user(), 7).pk == 7


@pytest.mark.parametrize("arguments", [{}, {"key": None}, {"listing": True}])
def test_gifts_and_pledges_belong_to_the_giver(rows, monkeypatch, arguments):
    monkeypatch.setattr(views_member, "require_feature", lambda space, key: space)
    rows.space = Makerspace(pk=7, public_site_enabled=False)
    with pytest.raises(NotFound) as refused:
        views_member.member_space(_user(), 7, **arguments)
    assert refused.value.detail == NotFound().detail
    rows.own = True
    assert views_member.member_space(_user(), 7, **arguments).pk == 7


def test_only_the_lists_are_open_where_anybody_may_give(rows, monkeypatch):
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *args: True)
    monkeypatch.setattr(views_member, "require_feature", lambda space, key: space)
    rows.space = Makerspace(pk=7, public_site_enabled=True)
    assert views_member.member_space(_user(), 7, listing=True).pk == 7
    with pytest.raises(NotFound):
        views_member.member_space(_user(), 7, key=None)


@pytest.mark.parametrize("found, offered, hidden", [
    (None, True, True), (Makerspace(pk=7), False, True), (Makerspace(pk=7), True, False)])
def test_an_offer_counts_in_a_live_space_only(rows, found, offered, hidden):
    rows.space = found
    if hidden:
        with pytest.raises(NotFound):
            space_relation_rows.hide_unless_offered(_user(), 7, lambda space: offered)
    else:
        space_relation_rows.hide_unless_offered(_user(), 7, lambda space: offered)


def test_a_platform_account_is_left_to_its_own_refusal(rows):
    space_relation_rows.hide_unless_own(User(pk=6, account_kind="platform"), 7, Event.objects.none())


@pytest.mark.parametrize("off", ["public_site_enabled", "public_inventory_enabled", "public_inventory", "request_workflow",
                                 "loans.enabled", None])
def test_a_space_lends_in_public_with_every_part_on(monkeypatch, off):
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda space, key: key != off)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda space, key: key != off)
    space = Makerspace(pk=7, **{name: name != off for name in ("public_site_enabled", "public_inventory_enabled")})
    assert public_lending.lends_in_public(space) is (off is None)


@pytest.mark.parametrize("events, site, public_rows, sells", [
    (False, True, True, False), (True, True, False, True), (True, False, True, True), (True, False, False, False)])
def test_a_space_sells_tickets_in_public(rows, monkeypatch, events, site, public_rows, sells):
    monkeypatch.setattr(views_ticketing_orders, "module_enabled", lambda *args: events)
    rows.own = public_rows
    public_sale = views_ticketing_orders.has_public_sale(7)
    assert views_ticketing_orders.sells_in_public(Makerspace(pk=7, public_site_enabled=site), public_sale) is sells


@pytest.mark.parametrize("found", [None, Makerspace(pk=7, public_site_enabled=False), Makerspace(pk=7, public_site_enabled=True)])
@pytest.mark.parametrize("answer", [False, True])
def test_both_sale_questions_are_asked_whatever_is_found(rows, monkeypatch, found, answer):
    asked = []
    monkeypatch.setattr(QuerySet, "exists", lambda self: asked.append(self.model) or answer)
    monkeypatch.setattr(views_ticketing_orders, "module_enabled", lambda *args: True)
    rows.space = found
    with pytest.raises((NotFound, Reached)):
        _shop(_user())
    assert asked[:2] == [Event, EventSeries]
