"""Failed wallet output consumes no signing slot, debt, pass update or issuance audit."""
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.card_designs import storage
from apps.card_designs.models import WalletPass
from apps.card_designs.wallet import google, service
from apps.evidence.storage import StorageUnavailable
from apps.managed_hosting.platform_limits import platform_used
from apps.payments.models import Payment
from tests.card_designs.test_wallet_worker_limits_cx7_p4b import setup, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("platform,own", [("apple", False), ("google", False), ("google", True)])
def test_failed_wallet_build_retries_same_job_without_spending_capacity_or_charging(platform, own, monkeypatch):
    space, jobs = setup(monkeypatch, own=own, platform=platform)
    before, money = snapshot(), list(Payment.objects.values())
    original = storage.put_bytes if platform == "apple" else google.save_link
    failed = Mock(side_effect=StorageUnavailable("Wallet output unavailable"))
    module, name = (storage, "put_bytes") if platform == "apple" else (google, "save_link")
    monkeypatch.setattr(module, name, failed)
    with pytest.raises(StorageUnavailable, match="Wallet output unavailable"):
        service.issue_from_job(jobs[0])
    failed.assert_called_once()
    assert snapshot() == before
    assert list(Payment.objects.values()) == money == []
    assert platform_used(space, "platform_wallet_monthly") == 0
    assert AuditLog.objects.filter(makerspace=space, action="wallet_pass.issued").count() == 0
    monkeypatch.setattr(module, name, original)
    jobs[0].refresh_from_db()
    assert service.issue_from_job(jobs[0]) is True
    row = WalletPass.objects.get(pk=jobs[0].params["pass_id"])
    assert row.content_digest != "" and row.last_updated_at is not None
    assert WalletPass.objects.filter(makerspace=space).count() == 2
    assert AuditLog.objects.filter(makerspace=space, action="wallet_pass.issued").count() == 1
    assert platform_used(space, "platform_wallet_monthly") == (0 if own else 1)
    assert Payment.objects.count() == 0
