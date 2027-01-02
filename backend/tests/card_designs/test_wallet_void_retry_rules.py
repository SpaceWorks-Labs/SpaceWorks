"""backend-B17 r2 F1: the sweep's back-off filter and Google's "gone" answer (database-free)."""
from datetime import timedelta
from types import SimpleNamespace

import httpx
from django.utils import timezone

from apps.card_designs.wallet import google, push


def test_a_410_for_a_voided_pass_counts_as_revoked(monkeypatch):
    monkeypatch.setattr(google, "google_for", lambda *_: SimpleNamespace())
    monkeypatch.setattr(google, "_access_token", lambda *_: "token")
    monkeypatch.setattr(google, "wallet_object", lambda *a, **k: {"id": "x"})
    monkeypatch.setattr(google.httpx, "patch", lambda *a, **k: httpx.Response(410))
    voided = SimpleNamespace(makerspace_id=1, serial="s", voided_at=timezone.now())
    assert google.push_update(voided, {}) is True
    voided.voided_at = None
    assert google.push_update(voided, {}) is False


def test_the_back_off_only_holds_voided_passes_past_the_quick_attempts():
    now = timezone.now()
    assert dict(push.backed_off_voids(now).children) == {
        "voided_at__isnull": False, "push_attempts__gte": push.MAX_PUSH_ATTEMPTS,
        "last_push_failed_at__gt": now - timedelta(days=1)}
