"""A space the person has nothing to do with answers member routes like a missing one. No database."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from django.core import signing
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import User
from apps.makerspaces import guardian_link, member_usage_views, space_relation, views_community_member, views_guest_passes
from apps.payments import views_refund_member


def person(**fields):
    return SimpleNamespace(**{"account_kind": "member", "is_active": True, "access_status": "active",
                              "retired_at": None, "merged_into_id": None, **fields})


@pytest.fixture
def stranger(monkeypatch):
    """Nobody has anything to do with space 7, which exists and has every switch off."""
    monkeypatch.setattr(space_relation, "has_to_do_with", lambda *args: False)
    space = SimpleNamespace(pk=7)
    found = MagicMock()
    found.filter.return_value.first.return_value = space
    for module in (views_guest_passes, views_community_member, member_usage_views):
        monkeypatch.setattr(module, "servable_queryset", lambda *args, **kwargs: found)
    monkeypatch.setattr(views_guest_passes, "membership_feature_on", lambda *args: False)
    monkeypatch.setattr(member_usage_views, "get_object_or_404", lambda *args, **kwargs: space)
    return person()


@pytest.mark.parametrize("call", [
    lambda user: views_guest_passes._space(user, 7),
    lambda user: views_guest_passes._space(user, 7, "day_passes"),
    lambda user: views_community_member._space(user, 7, "volunteer_credit"),
    lambda user: member_usage_views.MemberUsageView().get(SimpleNamespace(user=user), 7),
])
def test_a_stranger_gets_not_found(stranger, call):
    with pytest.raises(NotFound):
        call(stranger)


def test_a_restricted_stranger_gets_not_found_too(stranger):
    with pytest.raises(NotFound):
        views_community_member._space(person(access_status="restricted"), 7)


def test_the_space_is_decided_before_a_refund_request_body_is_read(monkeypatch):
    monkeypatch.setattr(views_refund_member, "member_may_see_own_charges", lambda *args: False)
    with pytest.raises(PermissionDenied):
        views_refund_member.MemberRefundRequestView().post(SimpleNamespace(user=person(), data={}), 7, 1)


@pytest.mark.parametrize("found", [None, SimpleNamespace(pk=7)])
def test_the_usage_page_does_not_look_the_space_up_for_a_stranger(stranger, monkeypatch, found):
    looked_up = MagicMock(return_value=found)
    monkeypatch.setattr(member_usage_views, "get_object_or_404", looked_up)
    with pytest.raises(NotFound):
        member_usage_views.MemberUsageView().get(SimpleNamespace(user=stranger), 7)
    looked_up.assert_not_called()


def test_a_space_that_sells_day_passes_shows_them_to_anybody(stranger, monkeypatch):
    monkeypatch.setattr(views_guest_passes, "membership_feature_on", lambda *args: True)
    monkeypatch.setattr(views_guest_passes, "require_member_account", lambda user: None)
    monkeypatch.setattr(views_guest_passes, "require_membership_feature", lambda space, feature: space)
    assert views_guest_passes._space(stranger, 7, "day_passes").pk == 7
    with pytest.raises(NotFound):  # the guest passes themselves stay with the people who have one
        views_guest_passes._space(stranger, 7)


def test_a_platform_account_is_left_to_its_own_refusal(monkeypatch):
    asked = MagicMock(return_value=False)
    monkeypatch.setattr(space_relation, "has_to_do_with", asked)
    space_relation.hide_from_strangers(person(account_kind="platform"), 7)
    asked.assert_not_called()


class Rows:
    def __init__(self, found, asked):
        self.found, self.asked = found, asked

    def exists(self):
        self.asked.append(self.found)
        return self.found


LATE_TIES = {
    "charges": "apps.payments.member_access.member_may_see_own_charges",
    "event": "apps.makerspaces.space_relation._has_event_place",
    "organization": "apps.accounts.rbac_organizations._org_actions_for",
    "grant": "apps.makerspaces.resource_grant_sources.has_authority",
}


@pytest.mark.parametrize("rows, late, related, asked", [
    ([True, False], None, True, [True]),  # the first tie settles it
    ([False, True], None, True, [False, True]),
    *(([False], late, True, [False]) for late in LATE_TIES),
    ([False, False], None, False, [False, False]),
])
def test_one_tie_of_any_kind_is_enough(monkeypatch, rows, late, related, asked):
    seen = []
    monkeypatch.setattr(space_relation, "_own_rows", lambda *args: (Rows(found, seen) for found in rows))
    for name, path in LATE_TIES.items():
        monkeypatch.setattr(path, lambda *args, _found=name == late, **kwargs: {"any"} if _found else set())
    assert space_relation.has_to_do_with(person(), 7) is related
    assert seen == asked


def test_every_lookup_is_made_for_an_archived_space_too(monkeypatch):
    """The questions are counted by the statements that would be sent: no lookup may depend on the space's state."""
    from django.db.models.sql.compiler import SQLCompiler
    from django.core.exceptions import EmptyResultSet
    sent = []

    def send(self, *args, **kwargs):
        try:
            sent.append(self.as_sql()[0])
        except EmptyResultSet:
            pass  # Django sends nothing for a question it can answer itself

    monkeypatch.setattr(SQLCompiler, "execute_sql", send)
    monkeypatch.setattr(SQLCompiler, "has_results", lambda self: bool(self.execute_sql()))
    monkeypatch.setattr(SQLCompiler, "results_iter", lambda self, *args, **kwargs: iter(self.execute_sql() or ()))
    monkeypatch.setattr("apps.accounts.address_ownership.confirmed_address", lambda user: "pat@example.org")
    counts = []
    for archived in (set(), {7}):
        monkeypatch.setattr("apps.accounts.rbac.archived_makerspace_ids", lambda archived=archived: archived)
        sent.clear()
        assert space_relation.has_to_do_with(User(pk=5, is_active=True, access_status="active"), 7) is False
        counts.append(len(sent))
    assert counts[0] == counts[1] > 15


def test_a_joint_event_booked_through_the_space_counts_and_is_asked_open(monkeypatch):
    from django.db.models import QuerySet
    from apps.tenant_rls.context import current, tenant_context
    asked = []
    monkeypatch.setattr(QuerySet, "exists", lambda self: asked.append((current(), str(self.query))) or True)
    with tenant_context(7):
        assert space_relation._has_event_place(User(pk=5), 7) is True
        assert current().scope == {7}
    (binding, query), = asked
    where = query.split(" WHERE ")[1]
    assert binding is None and '"registered_via_makerspace_id" = 7' in where and '"makerspace_id" = 7' in where
    assert '"member_id" = 5' in where


OWN = {"MakerspaceMembership", "GuestPass", "MinorProfile", "GuardianConsent", "MembershipRequest",
       "HardwareRequest", "PublicToolLoan", "Booking", "MachineServiceRequest", "PresenceSession", "VolunteerHourEntry",
       "VolunteerCredit"}


@pytest.mark.parametrize("address, invited", [("", []), ("pat@example.org", ["GuestPassInvite", "MembershipRequest"])])
def test_every_kind_of_own_row_is_asked_for_in_this_space_only(monkeypatch, address, invited):
    monkeypatch.setattr("apps.accounts.address_ownership.confirmed_address", lambda user: address)
    asked = list(space_relation._own_rows(User(pk=5), 7))
    names = [rows.model.__name__ for rows in asked]
    assert set(names[:len(OWN)]) == OWN and names[len(OWN):] == invited
    for rows in asked:
        assert "makerspace_id" in str(rows.query).split(" WHERE ")[1] and " 7" in str(rows.query)


def test_staff_who_never_joined_as_a_member_count():
    first = next(space_relation._own_rows(User(pk=5), 7))
    where = str(first.query).split(" WHERE ")[1]
    assert '"track" = community OR' in where and '"track" = staff' in where and "status" not in where


@pytest.mark.parametrize("recorded", [True, False])
def test_only_a_link_we_signed_for_this_space_names_it(monkeypatch, recorded):
    rows = MagicMock()
    rows.filter.return_value.exists.return_value = recorded
    monkeypatch.setattr("apps.makerspaces.models.MinorProfile.objects", rows)
    token = signing.dumps({"p": 3, "s": "x"}, salt=guardian_link.SALT)
    assert guardian_link.names(token, 7) is recorded
    rows.filter.assert_called_once_with(pk=3, makerspace_id=7)
    for bad in (None, 5, "", "made-up", token + "x", signing.dumps({"p": 3}, salt="another"),
                signing.dumps({"q": 3}, salt=guardian_link.SALT)):
        assert guardian_link.names(bad, 7) is False
    assert rows.filter.call_count == 1


@pytest.mark.parametrize("named", [True, False])
def test_the_holder_of_a_guardian_link_is_no_stranger(stranger, monkeypatch, named):
    monkeypatch.setattr(guardian_link, "names", lambda token, makerspace_id: named)
    monkeypatch.setattr(views_community_member, "require_member_account", lambda user: None)
    monkeypatch.setattr(views_community_member, "get_object_or_404", lambda *args, **kwargs: SimpleNamespace(pk=7))
    if named:
        assert views_community_member._space(stranger, 7, link="token").pk == 7
    else:
        with pytest.raises(NotFound):
            views_community_member._space(stranger, 7, link="token")
