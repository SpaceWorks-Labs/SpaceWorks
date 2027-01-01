"""An uploaded photo that is deleted also loses its name on the batch item. That write holds the space, comes after the
store, and a space that takes no writes never turns a finished cancel into an error."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.card_designs import photo_batch, photo_batch_apply, photo_batch_files
from apps.card_designs.models import CardPhotoBatch, CardPhotoBatchItem
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db
DRAFT, CANCELLED = CardPhotoBatch.State.DRAFT, CardPhotoBatch.State.CANCELLED


def _batch(space, key, *, days=1, state=DRAFT):
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", state=state,
                                          expires_at=timezone.now() + timedelta(days=days))
    CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.png", file_key=key)
    return batch


@pytest.fixture
def steps(monkeypatch):
    """What happens, in order: the store, the space lock, and what the item still names when the space is held."""
    found = []

    def discard(key):
        found.append(("store", key))
        return True

    def hold(space_id):
        names = CardPhotoBatchItem.objects.filter(batch__makerspace_id=space_id).values_list("file_key", flat=True)
        found.append(("space", space_id, *names))

    monkeypatch.setattr(photo_batch, "discard_file", discard)
    monkeypatch.setattr(photo_batch_apply, "discard_file", discard)
    monkeypatch.setattr(photo_batch_files, "hold_space", hold)
    monkeypatch.setattr(photo_batch, "hold_space", hold)
    return found


def test_a_cancelled_batch_forgets_its_file_with_the_space_held(steps):
    space = card_space("batch-name-cancel")
    batch = _batch(space, "tmp/a")
    photo_batch.cancel(None, batch, space)
    assert steps == [("store", "tmp/a"), ("space", space.pk, "tmp/a")]
    assert batch.items.get().file_key == ""


def test_an_applied_photo_forgets_its_file_with_the_space_held(steps, django_capture_on_commit_callbacks):
    space = card_space("batch-name-applied")
    item = _batch(space, "tmp/b").items.get()
    with django_capture_on_commit_callbacks(execute=True):
        photo_batch_apply._discard_after_commit(space.pk, item.pk, "tmp/b")
    assert steps == [("store", "tmp/b"), ("space", space.pk, "tmp/b")]
    item.refresh_from_db()
    assert item.file_key == ""


@pytest.mark.parametrize("refusal", [NotFound(), SourceMigrationGateClosed("moving")])
def test_a_space_that_closed_meanwhile_keeps_the_name_and_the_cancel_stands(steps, monkeypatch, refusal):
    def closed(_space_id):
        raise refusal

    space = card_space("batch-name-closed")
    batch = _batch(space, "tmp/c")
    monkeypatch.setattr(photo_batch_files, "hold_space", closed)
    photo_batch.cancel(None, batch, space)
    batch.refresh_from_db()
    assert (batch.state, batch.items.get().file_key) == (CANCELLED, "tmp/c")


def test_the_sweep_leaves_a_closed_space_alone_and_goes_on_with_the_next(steps, monkeypatch):
    closed, open_ = card_space("batch-sweep-closed"), card_space("batch-sweep-open")
    waiting, due = _batch(closed, "tmp/closed", days=-2), _batch(open_, "tmp/open", days=-1)
    hold = photo_batch.hold_space

    def only_open(space_id):
        if space_id == closed.pk:
            raise SourceMigrationGateClosed("moving")
        hold(space_id)

    monkeypatch.setattr(photo_batch, "hold_space", only_open)
    photo_batch.purge_expired_batches()
    waiting.refresh_from_db()
    due.refresh_from_db()
    assert (waiting.state, waiting.items.get().file_key) == (DRAFT, "tmp/closed")
    assert (due.state, due.items.get().file_key) == (CANCELLED, "")
    assert [step for step in steps if step[0] == "store"] == [("store", "tmp/open")]
    assert steps[0] == ("space", open_.pk, "tmp/open")  # the space is held before the batch is closed


def test_a_photo_the_store_keeps_is_tried_again_later_with_the_space_held(steps, monkeypatch):
    space = card_space("batch-sweep-kept")
    batch = _batch(space, "tmp/kept", days=-1, state=CANCELLED)
    monkeypatch.setattr(photo_batch, "discard_file", lambda key: steps.append(("store", key)))
    photo_batch.purge_expired_batches()
    batch.refresh_from_db()
    assert batch.cleanup_retry_at > timezone.now() and batch.items.get().file_key == "tmp/kept"
    assert [step[0] for step in steps] == ["space", "store", "space"]
