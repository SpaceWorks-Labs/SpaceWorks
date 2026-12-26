"""screens-01a-r5 L5: the pay link mail says exactly when the link ends, on the space's clock. No database."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from apps.payments import pay_links


def test_the_mail_names_the_date_the_time_and_the_zone(monkeypatch):
    sent = {}
    monkeypatch.setattr("apps.operations.notifications_p2.direct_mail_unless_routed", lambda **values: sent.update(values))
    payment = NS(makerspace=NS(name="Forge", timezone="Asia/Kolkata"), currency="inr", amount="75.00", subject_label="Fee")
    # Still 27 October in UTC, already 2 in the morning of the 28th in the space.
    pay_links._send(payment, "tok", "payer@example.test", NS(pk=9, expires_at=datetime(2026, 10, 27, 20, 30, tzinfo=timezone.utc)))
    assert "This link expires on Oct. 28, 2026, 2 a.m. IST." in sent["text"]
