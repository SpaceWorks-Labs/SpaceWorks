from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from apps.card_designs import serializers


def test_download_ready_uses_the_same_expiry_boundary_as_download(monkeypatch):
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    monkeypatch.setattr(serializers.timezone, "now", lambda: now)
    job = SimpleNamespace(state="succeeded", result_key="private-result", result_expires_at=now)
    assert serializers.CardJobSerializer().get_download_ready(job) is False
    job.result_expires_at = now + timedelta(seconds=1)
    assert serializers.CardJobSerializer().get_download_ready(job) is True
