"""A space that closes while a picture is prepared gets no claim for its file and no file."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.card_designs import stored_photo
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.models import SourceMigrationGate
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_space_that_closes_before_the_claim_gets_no_claim_and_no_file(monkeypatch):
    space, stored, key = card_space("claim-closed"), [], "member-cards/claim-closed.png"

    def freeze_while_preparing(data, **_kwargs):
        now = timezone.now()
        SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
            "state": "quiesced", "owner_id": uuid4(), "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})
        return b"png", 1, 1, "#000000"

    monkeypatch.setattr(stored_photo, "normalise", freeze_while_preparing)
    monkeypatch.setattr("apps.card_designs.storage.put_bytes", lambda *args: stored.append(args))
    with pytest.raises(SourceMigrationGateClosed):
        stored_photo.store_new_photo(b"raw", key, space.pk)
    assert not stored
    assert not TenantPurgeObjectReceipt.objects.filter(object_key=key).exists()
