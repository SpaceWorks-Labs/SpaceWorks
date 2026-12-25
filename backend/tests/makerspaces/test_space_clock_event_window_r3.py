"""A loan notice about an event gives the event's window on the event's own clock (decision 2306)."""
from datetime import datetime, timedelta, timezone as dt_timezone

from apps.makerspaces.models import Makerspace


def test_a_loan_notice_gives_the_events_window_on_the_events_clock():
    from apps.hardware_requests.loan_event_notice import annotate

    start = datetime(2027, 1, 15, 17, 0, tzinfo=dt_timezone.utc)
    event = {"title": "Meetup", "starts_at": start, "ends_at": start + timedelta(hours=2),
             "timezone_name": "Europe/Berlin"}
    text = annotate({"subject": "Loan", "text": "Body"}, event, Makerspace(name="Lab", slug="lab", timezone="Asia/Kolkata"))["text"]
    assert "6 p.m. CET" in text and "IST" not in text
