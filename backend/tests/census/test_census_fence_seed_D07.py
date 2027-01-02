"""The census fence seed builds worlds without weakening the mapped-write fence."""
import pytest
from django.db import connection, transaction

from apps.encryption.models import PiiGlobalWriteFence
from apps.encryption.write_fence import PiiWriteFenced, assert_mapped_write_allowed

pytestmark = pytest.mark.django_db(transaction=True)


def test_missing_global_fence_still_refuses_mapped_writes():
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(f"TRUNCATE TABLE {PiiGlobalWriteFence._meta.db_table}")  # 1290 sweep: global DELETE is unconditional, so truncate the singleton inside the rollback; backend/apps/encryption/migrations/0004_pii_write_fence.py:74
        with pytest.raises(PiiWriteFenced) as caught:  # 1290 sweep: check the mapped-write exception after truncation; backend/apps/encryption/write_fence.py:31
            assert_mapped_write_allowed(None)
        assert str(caught.value.__cause__).splitlines()[0] == "pii write fence missing"  # 1290 sweep: require the missing-singleton refusal specifically; backend/apps/encryption/migrations/0007_tenant_import_fence_operation.py:15
        transaction.set_rollback(True)


def test_seeded_fence_allows_mapped_writes_and_is_never_reopened():
    PiiGlobalWriteFence.objects.get_or_create(pk=1)
    assert_mapped_write_allowed(None)
    row = PiiGlobalWriteFence.objects.get(pk=1)
    assert row.state == row.State.OPEN
