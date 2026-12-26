""""This wasn't me" when one space refuses the change: the others still end, and what is left is dead anyway."""

from contextlib import nullcontext

from django.db import DatabaseError

from apps.accounts import security_not_me_left, security_not_me_links
from apps.events import calendar_feed_tokens, services_calendar_feeds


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
