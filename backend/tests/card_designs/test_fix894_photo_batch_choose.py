"""FIX-894 (D03 round 8): photo_batch.choose re-reads the batch and item FOR UPDATE inside its transaction."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.card_designs import photo_batch
from apps.card_designs.models_cutout import CardPhotoBatch, CardPhotoBatchItem
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _batch(space):
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", expires_at=timezone.now() + timedelta(days=1))
    item = CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.png")
    return batch, item


def test_a_stale_open_copy_cannot_choose_on_a_batch_that_was_cancelled_meanwhile():
    space = card_space("fix894-choose")
    batch, item = _batch(space)
    stale = CardPhotoBatch.objects.get(pk=batch.pk)
    CardPhotoBatch.objects.filter(pk=batch.pk).update(state=CardPhotoBatch.State.CANCELLED)
    with pytest.raises(ValidationError):
        photo_batch.choose(stale, space, None, item.pk, decision="skip")
    item.refresh_from_db()
    assert item.decision == CardPhotoBatchItem.Decision.APPLY


def test_choose_still_records_a_skip_on_an_open_batch():
    space = card_space("fix894-choose-ok")
    batch, item = _batch(space)
    result = photo_batch.choose(batch, space, None, item.pk, decision="skip")
    assert result.decision == "skip"
    item.refresh_from_db()
    assert item.decision == "skip"
