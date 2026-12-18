from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.card_designs import photo_batch
from tests.card_designs.flow_cd_world import pair, rich_world, send
from tests.l3_local.helpers import manager

pytestmark = pytest.mark.django_db


def test_photo_batch_review_requires_pii_window_and_mutations_audit_the_editor(monkeypatch):
    w = rich_world("batch-review-audit")
    actor = manager(w.space, "editor")
    root = User.objects.create_superuser("batch-audit-root", email="root@example.test", password="strong-password")
    args = {"makerspace_id": w.space.pk, "batch_id": w.batch.pk}
    assert pair(send(root, "admin-card-photo-batch", args, method="get")) == (403, "pii_access_required")
    assert pair(send(actor, "admin-card-photo-batch", args, method="get")) == (200, None)
    for location in ("apps.card_designs.photo_batch.put_bytes", "apps.makerspaces.storage_reservations.reserve",
                     "apps.makerspaces.storage_reservations.record_final_key"):
        monkeypatch.setattr(location, Mock())
    image = BytesIO()
    Image.new("RGB", (10, 10)).save(image, "PNG")
    upload = SimpleUploadedFile("holder.png", image.getvalue(), content_type="image/png")
    assert photo_batch.add_files(w.batch, w.space, None, [upload], actor=actor) == 0
    item = w.batch.items.get()
    photo_batch.choose(w.batch, w.space, None, item.pk, decision="skip", actor=actor)
    for action in ("card_photo_batch.files_added", "card_photo_batch.item_chosen"):
        row = AuditLog.objects.get(action=action, target_id=str(w.batch.pk))
        assert row.actor_id == actor.pk and row.makerspace_id == w.space.pk


def test_expired_batch_does_not_sign_photos_before_the_cleanup_sweep(monkeypatch):
    w = rich_world("expired-batch-links")
    w.batch.expires_at = timezone.now() - timedelta(seconds=1)
    w.batch.save(update_fields=["expires_at"])
    w.batch.items.create(filename="holder.png", position=1, file_key="private/photo")
    signer = Mock()
    monkeypatch.setattr(photo_batch, "signed_url", signer)
    args = {"makerspace_id": w.space.pk, "batch_id": w.batch.pk}
    response = send(w.sm, "admin-card-photo-batch", args, method="get")
    assert pair(response) == (200, None)
    assert response.json()["items"][0]["thumbnail_url"] == ""
    signer.assert_not_called()
