"""screens-01a-r6 F2: the TV gets each event's own zone, so it can show the event's own hour. No database."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from apps.presence import public_feed


class _Rows(list):
    def filter(self, *args, **kwargs):
        return self

    exclude = only = select_related = filter

    def order_by(self, *fields):
        return self


def test_a_calendar_row_carries_the_events_zone(monkeypatch):
    event = NS(pk=1, public_token="tok", title="Night build", timezone_name="Asia/Kolkata", location="", delivery_mode="in_person",
               starts_at=datetime(2027, 7, 15, 12, tzinfo=timezone.utc), ends_at=datetime(2027, 7, 15, 14, tzinfo=timezone.utc))
    monkeypatch.setattr(public_feed, "module_enabled", lambda space, module: True)
    monkeypatch.setattr(public_feed, "listed_events", lambda space: _Rows([event]))
    [row] = public_feed.calendar_events(NS(pk=3, timezone="Europe/Lisbon"), "2027-07",
                                        now=datetime(2027, 7, 1, tzinfo=timezone.utc))["events"]
    assert (row["title"], row["timezone_name"]) == ("Night build", "Asia/Kolkata")
