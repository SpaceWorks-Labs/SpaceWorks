"""servability-r3 F3: two purges at the same moment leave exactly one receipt for a file both spaces named; repeats ask once (F4)."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.inventory.models import InventoryProduct
from apps.makerspaces import purge_object_receipts
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_receipts import record_purge_object_receipts
from tests.purge_store_helpers import StoreClient

pytestmark = pytest.mark.django_db(transaction=True)
KEY = "inventory/shared/drill.png"


def test_the_last_of_two_purges_takes_the_shared_file(settings):
    spaces = [Makerspace.objects.create(name=name, slug=f"two-{name}") for name in ("a", "b")]
    rows = [InventoryProduct.objects.create(makerspace=space, name="Drill", image_key=KEY) for space in spaces]
    both_deleted = Barrier(2)

    def purge(space, row):
        """What a purge does around the question: its rows go first, uncommitted."""
        try:
            with transaction.atomic():
                InventoryProduct.objects.filter(pk=row.pk).update(image_key="")
                both_deleted.wait(timeout=30)
                return record_purge_object_receipts(space.pk, [], [KEY])
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        written = sorted(pool.map(purge, spaces, rows, timeout=60))
    assert written == [0, 2]  # the second takes the file and its staged copy
    assert TenantPurgeObjectReceipt.objects.filter(bucket=settings.PUBLIC_IMAGE_BUCKET, object_key=KEY).count() == 1


def test_a_hundred_repeats_ask_the_tables_once(settings, monkeypatch):
    now = timezone.now()
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions",
                        lambda *_args, **_kw: SimpleNamespace(absence_confirmed=True))
    TenantPurgeObjectReceipt.objects.bulk_create([TenantPurgeObjectReceipt(
        source_makerspace_id_snapshot=1, storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "",
        bucket=settings.PUBLIC_IMAGE_BUCKET, object_key=f"{number}.png", next_reconcile_at=now,
        last_reconciled_at=now) for number in range(100)])
    with CaptureQueriesContext(connection) as queries:
        assert purge_object_receipts.reconcile_purge_objects(now=now) == 100
    assert sum("inventory_inventoryproduct" in query["sql"] for query in queries) == 1
