"""screens-01a-r6 F1: the mail offering a ticket says exactly when the offer ends, on the event's clock. No database."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from apps.events import transfers


def test_the_offer_mail_names_the_exact_end_on_the_events_clock(monkeypatch):
    sent = {}
    monkeypatch.setattr("apps.operations.notifications_p2.direct_mail_unless_routed", lambda **values: sent.update(values))
    monkeypatch.setattr(transfers, "accept_url", lambda token, space: "/accept")
    # 02:00 on 28 October in Kolkata, still 27 October in the space's Lisbon.
    transfers.send_offer(NS(
        registration=NS(event=NS(title="Night build", timezone_name="Asia/Kolkata")),
        makerspace=NS(pk=3, name="Forge", timezone="Europe/Lisbon"), from_member=NS(display_name="Ada"),
        expires_at=datetime(2026, 10, 27, 20, 30, tzinfo=timezone.utc), token_digest="d" * 20, to_email="to@example.test"), "token")
    assert "The offer ends on Oct. 28, 2026, 2 a.m. IST." in sent["text"]
