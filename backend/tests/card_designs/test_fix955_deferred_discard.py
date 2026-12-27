"""FIX-955 (REVIEW-DEEPUX 6): staged photo files are deleted only after the chunk's transaction commits."""
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from apps.card_designs import photo_batch_apply
from apps.card_designs.models_cutout import CardPhotoBatch, CardPhotoBatchItem
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _applying(slug):
    space = card_space(slug)
    batch = CardPhotoBatch.objects.create(makerspace=space, kind="member_card", state=CardPhotoBatch.State.APPLYING,
                                          expires_at=timezone.now() + timedelta(days=1))
    item = CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="a.png", file_key="tmp/a.png",
                                             holder_id=1, decision="apply")
    return space, batch, item


def _run(space, batch):
    with mock.patch.object(photo_batch_apply.roster, "authorise", return_value=(space, None)), \
            mock.patch.object(photo_batch_apply, "_apply_item", return_value=""), \
            mock.patch("apps.tenant_migration.gate_runtime.assert_write_allowed", autospec=True):
        return photo_batch_apply.apply_chunk(batch.pk)


def test_storage_delete_waits_for_commit_and_a_rollback_never_runs_it(django_capture_on_commit_callbacks):
    space, batch, item = _applying("f955-discard")
    with mock.patch.object(photo_batch_apply, "discard_file", return_value=True) as discard:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            _run(space, batch)
        discard.assert_not_called()  # still inside the chunk's transaction: nothing deleted yet
        item.refresh_from_db()
        assert item.state == "applied" and item.file_key == "tmp/a.png"  # the key survives until the object is gone
        for callback in callbacks:  # the commit happened
            callback()
        discard.assert_called_once_with("tmp/a.png")
    item.refresh_from_db()
    assert item.file_key == ""


def test_a_failed_delete_keeps_the_key_for_a_retry(django_capture_on_commit_callbacks):
    space, batch, item = _applying("f955-discard-fail")
    with mock.patch.object(photo_batch_apply, "discard_file", return_value=False):
        with django_capture_on_commit_callbacks(execute=True):
            _run(space, batch)
    item.refresh_from_db()
    assert item.file_key == "tmp/a.png"
