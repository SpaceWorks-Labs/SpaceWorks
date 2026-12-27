"""FIX-906 (D03 round 9): batch cancel is a conditional claim, and a chunk is applied under the batch row claim."""
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.card_designs import photo_batch, photo_batch_apply
from apps.card_designs.models_cutout import CardPhotoBatch, CardPhotoBatchItem
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _batch(space, state=CardPhotoBatch.State.DRAFT):
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", state=state,
                                          expires_at=timezone.now() + timedelta(days=1))
    CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.png", file_key="tmp/a.png")
    return batch


def test_cancel_of_a_stale_draft_copy_does_not_overwrite_a_batch_that_went_applying():
    space = card_space("fix906-cancel")
    batch = _batch(space)
    stale = CardPhotoBatch.objects.get(pk=batch.pk)
    CardPhotoBatch.objects.filter(pk=batch.pk).update(state=CardPhotoBatch.State.APPLYING)
    with mock.patch.object(photo_batch, "discard_file") as discard:
        with pytest.raises(ValidationError):
            photo_batch.cancel(None, stale, space)
    discard.assert_not_called()
    batch.refresh_from_db()
    assert batch.state == CardPhotoBatch.State.APPLYING
    assert not AuditLog.objects.filter(action="card_photo_batch.cancelled").exists()


def test_cancel_of_an_open_batch_cancels_once_drops_the_photo_and_audits_once():
    space = card_space("fix906-cancel-ok")
    batch = _batch(space)
    with mock.patch.object(photo_batch, "discard_file", return_value=True):
        photo_batch.cancel(None, batch, space)
        with pytest.raises(ValidationError):
            photo_batch.cancel(None, batch, space)
    batch.refresh_from_db()
    assert batch.state == CardPhotoBatch.State.CANCELLED
    assert batch.items.get().file_key == ""
    assert AuditLog.objects.filter(action="card_photo_batch.cancelled").count() == 1


def test_apply_chunk_claims_only_an_applying_batch_and_applies_it_through_the_locked_body():
    space = card_space("fix906-chunk")
    open_batch = _batch(space)
    assert photo_batch_apply.apply_chunk(open_batch.pk) is False  # a draft is never applied
    applying = _batch(space, state=CardPhotoBatch.State.APPLYING)
    with mock.patch.object(photo_batch_apply, "_apply_locked", return_value=True) as body, \
            mock.patch("apps.tenant_migration.gate_runtime.assert_write_allowed", autospec=True):
        assert photo_batch_apply.apply_chunk(applying.pk) is True
    assert body.call_args.args[0].pk == applying.pk
