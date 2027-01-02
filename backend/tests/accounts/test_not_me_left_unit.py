""""This wasn't me" when one space refuses the change: the others still end, and what is left is dead anyway."""

import inspect
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import DatabaseError
from django.utils import timezone

from apps.accounts import security_not_me_left, security_not_me_links, security_not_me_methods, security_not_me_review
from apps.bookings import views_feed as booking_feed
from apps.events import calendar_feed_tokens, services_calendar_feeds
from apps.maintenance import calendar_feed as maintenance_feed
from apps.notifications import browser_alerts, browser_firebase_delivery


class Rows:
    """Three links; the space of the second refuses the write, so any write that includes it fails."""

    def __init__(self, live, pks=(1, 2, 3)):
        self.live, self.pks = live, pks
        self.model = type("Feed", (), {"_meta": type("Meta", (), {"label": "events.Feed"})})

    def values_list(self, *_args, **_kwargs):
        return list(self.pks)

    def filter(self, pk):
        return Rows(self.live, (pk,))

    def update(self, **_values):
        if 2 in self.pks:
            raise DatabaseError("space is being moved")
        self.live.difference_update(self.pks)
        return len(self.pks)


def test_one_refusing_space_does_not_keep_the_other_links_alive(monkeypatch):
    monkeypatch.setattr(security_not_me_links.transaction, "atomic", nullcontext)
    live = {1, 2, 3}
    assert security_not_me_links._revoke(Rows(live), {}, "now") == 2
    assert live == {2}


def _link(token_digest=b"one", pk=7):
    label = type("Meta", (), {"label": "events.PersonalCalendarFeed"})
    return type("Link", (), {"_meta": label, "pk": pk, "token_digest": token_digest})()


def test_a_link_made_again_is_not_the_one_that_ended():
    assert security_not_me_left.key(_link()) == security_not_me_left.key(_link(memoryview(b"one")))
    assert security_not_me_left.key(_link()) != security_not_me_left.key(_link(b"two"))


class Found:
    def __init__(self, row):
        self.row = row

    def __getattr__(self, _name):
        return lambda *args, **kwargs: self

    def first(self):
        return self.row


def test_the_calendar_readers_refuse_a_link_that_is_marked_dead(monkeypatch):
    raw = "a" * 43
    for module, model, call in (
            (calendar_feed_tokens, "PersonalCalendarFeed", lambda: calendar_feed_tokens.resolve(object(), raw, "me")),
            (services_calendar_feeds, "MemberCalendarFeed", lambda: services_calendar_feeds.resolve_feed(raw))):
        row = _link(module.token_digest(raw))
        monkeypatch.setattr(module, model, type("Model", (), {"objects": Found(row)}))
        monkeypatch.setattr(module, "is_dead", lambda _row: False)
        assert call() is row
        monkeypatch.setattr(module, "is_dead", lambda _row: True)
        assert call() is None


READERS = {
    "events.MemberCalendarFeed": services_calendar_feeds.resolve_feed,
    "events.PersonalCalendarFeed": calendar_feed_tokens.resolve,
    "bookings.BookingCalendarFeed": booking_feed.PublicBookingFeedView.get,
    "maintenance.MaintenanceCalendarFeed": maintenance_feed.resolve,
    "notifications.BrowserAlertSubscription": browser_alerts._deliver,
    "notifications.BrowserFirebaseRegistration": browser_firebase_delivery._deliver,
}


def test_every_kind_the_click_ends_has_a_reader_that_asks():
    ended = [label for label, _also in (*security_not_me_links.CALENDARS, *security_not_me_links.BROWSERS)]
    assert set(ended) == set(READERS)
    assert [label for label, read in READERS.items() if "is_dead(" not in inspect.getsource(inspect.unwrap(read))] == []


def test_a_click_and_the_daily_run_cannot_take_a_staff_role():
    for module in (security_not_me_left, security_not_me_methods, security_not_me_links):
        source = inspect.getsource(module)
        assert "staff_account_lifecycle" not in source and "revoke_staff_grants" not in source


class Alerts(list):
    def filter(self, *_args, **_kwargs):
        return self

    def exclude(self, kind):
        return Alerts(row for row in self if row.kind != kind)

    def order_by(self, *_fields):
        return Alerts(sorted(self, key=lambda row: row.sent_at))

    def first(self):
        return self[0] if self else None


@pytest.mark.parametrize("clicked", ["lockout", "new_device"])
def test_a_pause_after_wrong_passwords_dates_links_only(monkeypatch, clicked):
    now = timezone.now()
    paused = SimpleNamespace(kind="lockout", sent_at=now - timedelta(days=10), user_id=1)
    entry = SimpleNamespace(kind="new_device", sent_at=now, user_id=1)
    monkeypatch.setattr(security_not_me_methods, "_mailed", lambda _user: Alerts([paused, entry]))
    alert = paused if clicked == "lockout" else entry
    assert security_not_me_methods._since(alert) == paused.sent_at
    assert security_not_me_methods._since(alert, entered=True) == entry.sent_at
    monkeypatch.setattr(security_not_me_methods, "_mailed", lambda _user: Alerts([paused]))
    assert security_not_me_methods._since(paused, entered=True) is None


def test_an_unreadable_row_counts_as_listed_instead_of_failing_the_answer(monkeypatch):
    def broken(_item):
        raise DatabaseError("connection lost")

    monkeypatch.setattr(security_not_me_left, "_open_row", broken)
    assert security_not_me_left.is_open("events.PersonalCalendarFeed:7:abc") is True


def test_a_space_that_moved_away_is_not_written_again(monkeypatch):
    from apps.tenant_migration import gate_runtime
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    written = []
    monkeypatch.setattr(SourceMigrationGate, "objects", SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(exists=lambda: True)))
    monkeypatch.setattr(gate_runtime, "tenant_write", lambda space: written.append(space) or nullcontext())
    security_not_me_left._close_row(SimpleNamespace(makerspace_id=4))
    assert written == []


def test_the_click_enters_the_privacy_fence_before_it_locks_a_space():
    from apps.accounts import security_not_me

    source = inspect.getsource(security_not_me.use)
    assert 0 <= source.find("enter_pii_fence(()") < source.find("security_not_me_links.lock_first(user)")


def _given(at):
    membership = SimpleNamespace(pk=5, user=SimpleNamespace(display_name="Cara", username="cara"))
    row = SimpleNamespace(makerspace_id=2, makerspace=SimpleNamespace(name="North Lab"), created_at=at,
                          accepted_at=at)
    return row, membership


@pytest.fixture
def review(monkeypatch):
    now = timezone.now()
    monkeypatch.setattr(security_not_me_review, "_periods", lambda _user: [(now - timedelta(days=2), now)])
    monkeypatch.setattr(security_not_me_review, "_may_manage", lambda *_a: True)
    monkeypatch.setattr(security_not_me_review, "_may_remove", lambda *_a: True)
    monkeypatch.setattr(security_not_me_review, "_name", lambda _user, person, _space: person.display_name)
    monkeypatch.setattr(security_not_me_review, "_roles", lambda _held: "Machine Manager")
    monkeypatch.setattr(security_not_me_review, "_changed_at", lambda *_a: now)
    monkeypatch.setattr(security_not_me_left, "given",
                        lambda _user, _since: [_given(now - timedelta(days=1)), _given(now + timedelta(days=7))])
    return now


def test_only_invitations_of_the_unsafe_time_are_listed_with_the_role_held_now(review):
    [row] = security_not_me_review.invited_staff(object())
    assert (row["person"], row["role"], row["changed_at"]) == ("Cara", "Machine Manager", review)


def test_a_space_the_owner_no_longer_manages_gives_no_name_and_no_role(review, monkeypatch):
    monkeypatch.setattr(security_not_me_review, "_may_manage", lambda *_a: False)
    [row] = security_not_me_review.invited_staff(object())
    assert (row["can_remove"], row["person"], row["role"], row["membership_id"]) == (False, "", "", None)
    assert row["space"] == "North Lab"


def test_a_superadmin_without_a_window_reads_a_masked_name(monkeypatch):
    from apps.accounts import pii_presentation

    person = SimpleNamespace(display_name="Cara", username="cara")
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda *_a, **_k: False)
    assert security_not_me_review._name(object(), person, 2) == pii_presentation.MASK
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda *_a, **_k: True)
    assert security_not_me_review._name(object(), person, 2) == "Cara"


def test_only_the_click_ends_the_unsafe_time(monkeypatch):
    start, click = timezone.now() - timedelta(days=2), timezone.now() - timedelta(hours=1)
    entry = SimpleNamespace(meta={"staff_since": start.isoformat()}, created_at=click)
    later = SimpleNamespace(meta={"staff_since": start.isoformat()}, created_at=click + timedelta(minutes=30))
    monkeypatch.setattr(security_not_me_left, "_entries",
                        lambda: SimpleNamespace(filter=lambda **_kw: [entry, later]))
    assert security_not_me_review._periods(SimpleNamespace(pk=1)) == [(start, click), (start, later.created_at)]


def test_a_space_manager_is_shown_without_a_removal_the_staff_list_would_refuse(review, monkeypatch):
    monkeypatch.setattr(security_not_me_review, "_may_remove", lambda *_a: False)
    [row] = security_not_me_review.invited_staff(object())
    assert (row["can_remove"], row["person"], row["membership_id"]) == (False, "Cara", 5)
