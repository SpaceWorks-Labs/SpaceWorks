"""No database: whoever makes something that outlives a session locks the account of the request before it is stored."""

from unittest.mock import create_autospec
from contextlib import nullcontext
from inspect import unwrap
from types import SimpleNamespace
from unittest import mock

import pytest
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import password_reset_context as reset, services_staff_invitations as invitations
from apps.accounts.models import User
from apps.bookings import views_feed as booking_feed
from apps.events import calendar_feed_tokens as personal_feed, services_calendar_feeds as member_feed
from apps.maintenance import calendar_feed as maintenance_feed

ASKED = User(pk=7, username="sender")  # the account as the request signed in
SPACE = SimpleNamespace(pk=3)


@pytest.fixture
def ended(monkeypatch):
    """A session that ended a moment ago: the lock refuses it. Whatever is stored after that is an error."""
    seen = []

    def refuse(user):
        seen.append(user)
        raise AuthenticationFailed()

    for module in (invitations, booking_feed, personal_feed, member_feed, maintenance_feed):
        monkeypatch.setattr(module, "lock_session_user", refuse)
    for module in (invitations, personal_feed, member_feed, maintenance_feed):
        monkeypatch.setattr(module, "record" if hasattr(module, "record") else "audit",
                            mock.Mock(side_effect=AssertionError("stored")))
    return seen


def _refused(ended, call):
    with pytest.raises(AuthenticationFailed):
        call()
    assert len(ended) == 1 and ended[0] is ASKED  # not the row that was read again


@pytest.fixture
def sending(monkeypatch):
    monkeypatch.setattr(invitations, "staff_write", lambda space_id: nullcontext())
    monkeypatch.setattr(invitations, "scoped_space", lambda actor, pk, lock: (SPACE, User(pk=7, username="sender")))
    monkeypatch.setattr(invitations, "authority", lambda *args: None)
    monkeypatch.setattr(invitations, "limits_of", lambda *args: {})
    monkeypatch.setattr(invitations, "_create", mock.Mock(side_effect=AssertionError("stored")))
    accounts = "apps.accounts.staff_account_services."
    monkeypatch.setattr(accounts + "resolve_roles", lambda *args: [])
    monkeypatch.setattr(accounts + "resolve_machine_types", lambda *args: [])
    monkeypatch.setattr(accounts + "resolve_machines", lambda *args: [])


def test_a_new_invitation(ended, sending, monkeypatch):
    rows = mock.MagicMock()
    rows.filter.return_value = rows
    rows.order_by.return_value = rows
    rows.__iter__.return_value = iter(())
    rows.iterator.return_value = iter(())
    rows.first.return_value = None
    monkeypatch.setattr(invitations, "StaffInvitation", SimpleNamespace(objects=rows))
    _refused(ended, lambda: invitations.issue(ASKED, 3, email="new@example.test", roles=["inventory_manager"]))


def test_an_invitation_sent_again(ended, sending, monkeypatch):
    row = SimpleNamespace(role_snapshot=[], save=mock.Mock(side_effect=AssertionError("stored")))
    monkeypatch.setattr(invitations, "_open_row", lambda *args: row)
    _refused(ended, lambda: invitations.resend(ASKED, 3, 5))


def test_the_calendar_of_a_member(ended, monkeypatch):
    membership = SimpleNamespace(pk=4, makerspace_id=3)
    monkeypatch.setattr(member_feed, "lock_makerspace", create_autospec(member_feed.lock_makerspace, return_value=None))
    monkeypatch.setattr(member_feed, "require_module_locked", lambda *args: SPACE)
    monkeypatch.setattr(member_feed, "feature_enabled", lambda *args: True)
    with mock.patch.object(member_feed.MakerspaceMembership.objects, "select_for_update") as rows, \
            mock.patch.object(member_feed.MemberCalendarFeed, "objects") as feeds:
        rows.return_value.filter.return_value.first.return_value = membership
        _refused(ended, lambda: unwrap(member_feed.issue_or_rotate_feed)(membership, actor=ASKED))
    feeds.create.assert_not_called()


def test_the_calendar_of_a_person(ended, monkeypatch):
    monkeypatch.setattr(personal_feed, "lock_makerspaces", create_autospec(personal_feed.lock_makerspaces, return_value=None))
    with mock.patch.object(personal_feed.PersonalCalendarFeed, "objects") as feeds:
        _refused(ended, lambda: unwrap(personal_feed.issue_or_rotate)(SPACE, ASKED, "shifts"))
    feeds.create.assert_not_called()


def test_the_calendar_of_the_upkeep(ended, monkeypatch):
    monkeypatch.setattr(maintenance_feed.rbac, "scope_by_makerspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(maintenance_feed, "lock_makerspace_rows", create_autospec(maintenance_feed.lock_makerspace_rows))
    monkeypatch.setattr(maintenance_feed, "feed_space", lambda *args: SPACE)
    monkeypatch.setattr(maintenance_feed.rbac, "scope_verified_tenant", mock.Mock(side_effect=AssertionError("stored")))
    _refused(ended, lambda: unwrap(maintenance_feed.issue)(ASKED, SPACE))


def test_the_calendar_of_the_bookings(ended, monkeypatch):
    monkeypatch.setattr(booking_feed, "own_bookings", lambda *args: SimpleNamespace(exists=lambda: True))
    monkeypatch.setattr(booking_feed, "get_public_makerspace", lambda slug: SPACE)
    monkeypatch.setattr(booking_feed, "_require_owner", lambda *args: None)
    monkeypatch.setattr(booking_feed, "tenant_write", lambda pk: nullcontext())
    monkeypatch.setattr(booking_feed, "require_module_locked", lambda *args: SPACE)
    monkeypatch.setattr(booking_feed, "_feeds", mock.Mock(side_effect=AssertionError("stored")))
    _refused(ended, lambda: booking_feed.BookingFeedSettingsView().post(SimpleNamespace(user=ASKED), "lab"))


@pytest.mark.parametrize("state,allowed", [("active", True), ("restricted", False), ("suspended", False)])
def test_only_an_active_platform_account_gets_a_reset(monkeypatch, settings, state, allowed):
    settings.PLATFORM_STAFF_ORIGINS = ["https://staff.example.test"]
    monkeypatch.setattr(reset, "mail_available", lambda context: True)
    monkeypatch.setattr("apps.accounts.principal_guards.is_anonymous_requester", lambda user: False)
    root = User(pk=1, username="root", email="root@example.test", role=User.Role.SUPERADMIN, is_superuser=True,
                account_kind="platform", access_status=state)
    assert reset.reset_allowed(root, context="platform", origin="https://staff.example.test") is allowed
