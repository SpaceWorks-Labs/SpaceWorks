from datetime import datetime, timezone
from types import SimpleNamespace

from apps.events.certificates import merge, verification


def test_certificate_translates_the_explanation_and_preserves_the_issuer(monkeypatch):
    row = SimpleNamespace(
        issuer_name="Workshop Guild", status="active", event_title="Workshop", kind="attendance",
        event_starts_at=datetime(2026, 1, 1, tzinfo=timezone.utc), event_timezone_name="UTC",
        holder_name_public=False, serial="serial", sha256="digest", revocation_reason="event_cancelled",
    )
    monkeypatch.setattr(verification, "verified_row", lambda *_: row)
    monkeypatch.setattr(verification, "gettext", lambda message: f"translated: {message}")
    monkeypatch.setattr(merge, "frozen_merge", lambda _: {})
    assert verification.project(row.serial)["status_note"] == (
        "translated: This certificate is valid. It was issued by Workshop Guild."
    )
    row.status = "revoked"
    assert verification.project(row.serial)["status_note"] == (
        "translated: This certificate is no longer valid. translated: It was withdrawn because the event was cancelled."
    )
