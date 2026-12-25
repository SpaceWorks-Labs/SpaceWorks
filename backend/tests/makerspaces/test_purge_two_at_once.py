"""servability-r3 F3: two purges at the same moment leave exactly one receipt for a file both spaces named."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection, transaction

from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_receipts import record_purge_object_receipts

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
