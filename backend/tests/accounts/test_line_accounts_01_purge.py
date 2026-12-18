"""Archived-space cleanup can finish storage accounting once bytes are gone."""

import pytest
from django.utils import timezone

from apps.accounts.account_purge_objects import release_quota
from apps.accounts.models_account_purge import AccountPurgeObject
from apps.audit.models import AuditLog
from tests.accounts import deletion_factories as make


@pytest.mark.django_db
def test_release_stamp_and_quota_commit_once_in_archived_space():
    user, space = make.identity(), make.space()
    space.storage_bytes_used = 25
    space.archived_at = timezone.now()
    space.save(update_fields=["storage_bytes_used", "archived_at"])
    purge_object = AccountPurgeObject.objects.create(
        user=user, makerspace=space, bucket="public-images", object_key="member/archived.png",
        size_bytes=25, deleted_at=timezone.now(),
    )

    release_quota(purge_object.pk)
    purge_object.refresh_from_db()
    released_at = purge_object.quota_released_at
    assert released_at is not None

    release_quota(purge_object.pk)
    purge_object.refresh_from_db()
    space.refresh_from_db()
    assert purge_object.quota_released_at == released_at
    assert space.storage_bytes_used == 0
    assert AuditLog.objects.filter(makerspace=space, action="account.purge_object_quota_released").count() == 1
