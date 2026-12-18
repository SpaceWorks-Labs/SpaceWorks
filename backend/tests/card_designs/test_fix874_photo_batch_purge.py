"""FIX-874: the expiry sweep must not cancel a batch that started APPLYING after it was read."""
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.card_designs import photo_batch
from apps.card_designs.models import CardPhotoBatch, CardPhotoBatchItem
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _expired_batch(slug):
    space = card_space(slug)
    batch = CardPhotoBatch.objects.create(
        makerspace=space, kind="member_card", state=CardPhotoBatch.State.DRAFT,
        expires_at=timezone.now() - timedelta(hours=1))
    CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.jpg", file_key="card-photo-batches/a")
    return batch


def test_a_batch_that_starts_applying_after_the_read_is_not_cancelled(monkeypatch):
    batch = _expired_batch("fix874-pb-race")
    dropped = []
    monkeypatch.setattr(photo_batch, "discard_file", lambda key: dropped.append(key) or True)
    table, flipped = CardPhotoBatch._meta.db_table, []

    def flip_after_select(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if not flipped and sql.lstrip().upper().startswith("SELECT") and f'"{table}"' in sql:
            flipped.append(True)  # the apply worker wins the race right after the sweep's read
            CardPhotoBatch.objects.filter(pk=batch.pk).update(state=CardPhotoBatch.State.APPLYING)
        return result

    with connection.execute_wrapper(flip_after_select):
        photo_batch.purge_expired_batches()

    batch.refresh_from_db()
    assert flipped and batch.state == CardPhotoBatch.State.APPLYING
    assert dropped == [] and batch.items.get().file_key == "card-photo-batches/a"


def test_an_untouched_expired_draft_is_cancelled_and_loses_its_files(monkeypatch):
    batch = _expired_batch("fix874-pb-expire")
    monkeypatch.setattr(photo_batch, "discard_file", lambda key: True)
    photo_batch.purge_expired_batches()
    batch.refresh_from_db()
    assert batch.state == CardPhotoBatch.State.CANCELLED and batch.items.get().file_key == ""
