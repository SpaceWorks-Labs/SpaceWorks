"""The hosting invitation belongs to no space: its last moment is written with its zone (UTC)."""
from datetime import datetime, timezone as dt_timezone
from types import SimpleNamespace


def test_the_invitation_names_utc(monkeypatch):
    from apps.hosting_requests import notifications

    sent = {}
    monkeypatch.setattr(notifications, "invite_link", lambda _raw: "https://example.test/invite")
    monkeypatch.setattr(notifications, "_send", lambda _row, **mail: sent.update(mail) or "sent")
    row = SimpleNamespace(pk=1, invite_expires_at=datetime(2026, 12, 28, 2, 0, tzinfo=dt_timezone.utc),
                          invite_note="", applicant_email="a@example.test")
    notifications.send_invitation(row, "raw", "Harbour")
    assert "2 a.m. UTC" in sent["text_body"]
