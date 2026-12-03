from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.card_designs.models import WalletPass
from apps.card_designs.wallet import google, service
from tests.card_designs.flow_cd_world import rich_world

pytestmark = pytest.mark.django_db


def test_google_patch_refusal_does_not_advance_or_audit_the_pass(monkeypatch):
    w = rich_world("wallet-google-retry")
    row = WalletPass.objects.create(makerspace=w.space, member_card=w.mc, platform="google", serial="retry",
                                    auth_token_digest="digest", content_digest="old", generation=5)
    monkeypatch.setattr(google, "google_for", lambda *_: SimpleNamespace())
    monkeypatch.setattr(google, "_access_token", lambda *_: "test-token")
    monkeypatch.setattr(google, "wallet_object", lambda *args, **kwargs: {"id": "test-object"})
    patch = Mock(side_effect=[httpx.Response(503), httpx.Response(204)])
    monkeypatch.setattr(google.httpx, "patch", patch)
    monkeypatch.setattr(service, "pass_content", lambda *_: {"name": "New values"})
    monkeypatch.setattr(service, "update_allowed", lambda *_: True)
    last_updated = row.last_updated_at
    assert service.refresh("member_card", w.mc) == 0
    row.refresh_from_db()
    assert (row.generation, row.content_digest, row.last_updated_at) == (5, "old", last_updated)
    changes = AuditLog.objects.filter(action="wallet_pass.updated", target_id=str(row.pk))
    assert not changes.exists()
    assert service.refresh("member_card", w.mc) == 1
    row.refresh_from_db()
    assert row.generation == 6 and row.content_digest != "old"
    assert patch.call_count == 2 and changes.count() == 1


def test_sweep_retries_a_voided_pass_until_the_provider_accepts(monkeypatch):
    w = rich_world("wallet-void-retry")
    row = WalletPass.objects.create(makerspace=w.space, member_card=w.mc, platform="google", serial="void-retry",
                                    auth_token_digest="digest", content_digest="old", generation=5)
    now = timezone.now()
    WalletPass.objects.filter(pk=row.pk).update(voided_at=now, last_updated_at=now - timedelta(seconds=1))
    push = Mock(side_effect=[False, True])
    monkeypatch.setattr(google, "push_update", push)
    monkeypatch.setattr(service, "pass_content", lambda *_: {"standing": "revoked"})
    assert service.sweep_changed() == 0
    assert service.sweep_changed() == 1
    assert service.sweep_changed() == 0
    row.refresh_from_db()
    assert row.generation == 6 and push.call_count == 2
    assert AuditLog.objects.filter(action="wallet_pass.voided", target_id=str(row.pk)).count() == 1
