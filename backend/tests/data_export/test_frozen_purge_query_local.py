"""The clean-up of a frozen or moved space's archive must still see that space (review G3-6)."""
from django.utils import timezone

from apps.data_export.tasks import frozen_expired_jobs


def test_the_query_reaches_archived_and_paused_spaces():
    where = str(frozen_expired_jobs(timezone.now()).query).split(" WHERE ", 1)[1]
    # Building it reads nothing: no list of archived or paused spaces is taken out first.
    assert "archived_at" not in where and "lifecycle_state" not in where
    assert '"tenant_migration_sourcemigrationgate"."state"' in where
    assert "open" in where and "running" in where


def test_a_freeze_that_is_still_renewed_keeps_its_archive():
    where = str(frozen_expired_jobs(timezone.now()).query).split(" WHERE ", 1)[1]
    assert "quiesced" in where and '"lease_expires_at" >' in where
