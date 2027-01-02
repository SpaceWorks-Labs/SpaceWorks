"""Temporary card photos and card files are gone after 7 days in a paused space too (decision 1621). One that moved waits."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.card_designs import job_outputs, photo_batch, photo_batch_apply, storage, tasks
from apps.card_designs.models import CardJob, CardPhotoBatch, CardPhotoBatchItem
from apps.space_controls.models import SpaceControlState
from tests.closed_space_helpers import close, move_out
from tests.l3_local.helpers import card_space
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db
SHUT = pytest.mark.parametrize("how, kept", [("suspended", False), ("archived", False), ("migrated_out", True)])


def _shut(space, how):
    move_out(space) if how == "migrated_out" else close(space, how)


def _batch(space, state="draft"):
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", state=state,
                                          created_by=make_member(f"batch-{space.pk}", space),
                                          expires_at=timezone.now() - timedelta(minutes=1))
    CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.png", file_key=f"tmp/{space.pk}")
    return batch


@pytest.fixture
def deleted(monkeypatch):
    """Keys the store was asked to delete; it always succeeds."""
    keys = []
    monkeypatch.setattr(photo_batch, "discard_file", lambda key: keys.append(key) or True)
    monkeypatch.setattr(photo_batch_apply, "discard_file", lambda key: keys.append(key) or True)
    monkeypatch.setattr(storage, "delete", keys.append)
    monkeypatch.setattr(job_outputs, "delete", keys.append)
    return keys


@SHUT
def test_photos_of_an_unfinished_batch(deleted, how, kept):
    space = card_space(f"paused-draft-{how}")
    batch = _batch(space)
    _shut(space, how)
    photo_batch.purge_expired_batches()
    batch.refresh_from_db()
    key = f"tmp/{space.pk}"
    assert (batch.state, batch.items.get().file_key, deleted) == (
        ("draft", key, []) if kept else ("cancelled", "", [key]))


# Real commits: the files go after the commit, and the sweep's permit must still hold then.
@pytest.mark.django_db(transaction=True)
@SHUT
def test_photos_of_a_batch_that_stalled_while_it_was_applied(deleted, monkeypatch, how, kept):
    space = card_space(f"paused-stalled-{how}")
    batch = _batch(space, "applying")
    _shut(space, how)
    monkeypatch.setattr(photo_batch_apply, "apply_chunk", lambda pk: pytest.fail("a closed space gets no new photos"))
    assert photo_batch_apply.expire_stalled() == (0 if kept else 1)
    batch.refresh_from_db()
    key = f"tmp/{space.pk}"
    assert (batch.state, batch.items.get().file_key, deleted) == (
        ("applying", key, []) if kept else ("done", "", [key]))


@SHUT
def test_finished_card_files(deleted, how, kept):
    space, past = card_space(f"paused-files-{how}"), timezone.now() - timedelta(days=30)
    job = CardJob.objects.create(makerspace=space, kind="zip", idempotency_key=str(uuid4()), state="succeeded",
                                 finished_at=past, result_expires_at=past, result_key="r", parts=["p"])
    _shut(space, how)
    tasks.purge_expired_card_job_results.run()
    job.refresh_from_db()
    assert (job.result_key, job.parts, sorted(deleted)) == (("r", ["p"], []) if kept else ("", [], ["p", "r"]))


def test_the_permit_to_delete_never_attaches_photos_in_a_read_only_space(deleted, monkeypatch):
    """The resume runs without the sweep's permit, so a read-only space still refuses new photos."""
    from apps.space_controls.errors import SpaceReadOnly
    from apps.tenant_migration.gate_runtime import tenant_write
    space, refused = card_space("read-only-stalled"), []
    batch = _batch(space, "applying")
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})

    def chunk(_pk):
        try:
            with tenant_write(space.pk):
                pytest.fail("a read-only space took a write that creates records")
        except SpaceReadOnly:
            refused.append(True)
            raise

    monkeypatch.setattr(photo_batch_apply, "apply_chunk", chunk)
    assert photo_batch_apply.expire_stalled() == 1
    batch.refresh_from_db()
    assert refused and batch.state == "done"
