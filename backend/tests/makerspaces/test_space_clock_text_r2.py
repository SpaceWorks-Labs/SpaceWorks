"""Server text writes an event's time on the event's clock, anything else on the space's, zone named."""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace

from apps.events.models import Event
from apps.makerspaces.models import Makerspace

# 12:30 UTC on 20 December: 02:15 the next morning in Chatham (+13:45).
MOMENT = datetime(2026, 12, 20, 12, 30, tzinfo=dt_timezone.utc)


def _space(zone="Pacific/Chatham"):
    return Makerspace(name="Lab", slug="lab", timezone=zone)


def _event(zone="Europe/Berlin", starts_at=datetime(2027, 1, 15, 17, 0, tzinfo=dt_timezone.utc)):
    return Event(makerspace=_space("Asia/Kolkata"), title="Meetup", starts_at=starts_at,
                 ends_at=starts_at + timedelta(hours=2), timezone_name=zone)


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, **lookups):
        status = lookups.get("status")
        if status is None and "status__in" not in lookups:
            return self
        return _Rows([row for row in self.rows if row.status == status])

    def exclude(self, **_lookups):
        return self

    def select_related(self, *_names):
        return self

    order_by = select_related

    def count(self):
        return len(self.rows)

    def __getitem__(self, item):
        return self.rows[item]


def test_the_booking_confirmed_notice_is_on_the_spaces_clock(monkeypatch):
    from apps.bookings import member_notices
    from apps.bookings.models import Booking

    row = SimpleNamespace(status="confirmed", starts_at=MOMENT, space=SimpleNamespace(name="Room"))
    monkeypatch.setattr(member_notices, "module_enabled", lambda *_args: True)
    monkeypatch.setattr(Booking, "objects", _Rows([row]))
    feed = member_notices.booking_notices(SimpleNamespace(makerspace=_space(), user_id=1), MOMENT)
    body = next(item["body"] for item in feed if item["event"] == "booking_confirmed")
    assert "2:15" in body and "+1345" in body and "+00:00" not in body and "T12" not in body


def test_the_room_outage_mail_names_the_events_zone():
    from apps.events.linked_outage_notices import _copy

    outage = SimpleNamespace(mode="block", Mode=SimpleNamespace(BLOCK="block"), expected_back_at=MOMENT)
    _subject, text = _copy(outage, _event(), SimpleNamespace(name="Hall"))
    assert "1:30" in text and "CET" in text and "12:30" not in text


def test_the_loan_reminder_names_the_zone():
    from zoneinfo import ZoneInfo

    from apps.hardware_requests.loan_reminders import reminder_line

    loan = SimpleNamespace(pk=1, return_due_at=MOMENT, items=_Rows([]))
    line = reminder_line(loan, MOMENT - timedelta(days=1), ZoneInfo("Pacific/Chatham"))
    assert "2:15" in line and "+1345" in line


def test_event_mails_use_the_events_clock_and_bookings_the_spaces():
    from apps.integrations.email_templates_fablab import _interval, events_context

    when = events_context(_event(), "registered")["event"].when
    assert "6 p.m." in when and "CET" in when and "10:30" not in when
    assert "+1345" in _interval(MOMENT, MOMENT, "Pacific/Chatham")


def test_the_broadcast_date_placeholder_is_not_a_raw_utc_stamp(monkeypatch):
    from apps.events.programme import broadcast_placeholders

    monkeypatch.setattr(broadcast_placeholders, "public_url", lambda *_args: "")
    monkeypatch.setattr(broadcast_placeholders, "organizer_name", lambda _event: "Lab")
    event = _event("Asia/Kolkata", datetime(2026, 12, 20, 18, 0, tzinfo=dt_timezone.utc))
    value = broadcast_placeholders.placeholder_context(event, name="A", ticket_url="")["event_date"]
    assert "11:30" in value and "IST" in value and "+00:00" not in value and "T18" not in value
