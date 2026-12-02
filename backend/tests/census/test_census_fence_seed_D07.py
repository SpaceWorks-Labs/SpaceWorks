"""The census fence seed builds worlds without weakening the mapped-write fence."""
import pytest
from django.db import connection, transaction

from apps.encryption.models import PiiGlobalWriteFence
from apps.encryption.write_fence import PiiWriteFenced, assert_mapped_write_allowed

pytestmark = pytest.mark.django_db(transaction=True)


def test_missing_global_fence_still_refuses_mapped_writes():
    with transaction.atomic():
        # The ORM refuses to delete a fence row (global fences have no purge path), so
        # the scoped immutable-delete GUC plus raw SQL simulates a missing singleton.
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
            cursor.execute(f"DELETE FROM {PiiGlobalWriteFence._meta.db_table}")
        with pytest.raises(PiiWriteFenced):
            assert_mapped_write_allowed(None)
        transaction.set_rollback(True)


def test_seeded_fence_allows_mapped_writes_and_is_never_reopened():
    PiiGlobalWriteFence.objects.get_or_create(pk=1)
    assert_mapped_write_allowed(None)
    row = PiiGlobalWriteFence.objects.get(pk=1)
    assert row.state == row.State.OPEN
