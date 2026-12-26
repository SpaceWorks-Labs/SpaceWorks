"""servability-r3 F1: a purge that is bound to one space still sees that another space names a file."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.inventory.models import InventoryProduct
from apps.makerspaces import lifecycle, purge_object_receipts
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_references import held_objects
from apps.tenant_rls.context import current, tenant_context
from apps.tenant_rls.role_contract import probe_role
from tests.purge_store_helpers import StoreClient
from tests.test_makerspace_lifecycle import authenticated_client, make_superadmin

from .conftest import PROBE

pytestmark = pytest.mark.django_db(transaction=True)
KEY = "inventory/shared/drill.png"


@pytest.fixture
def shared(spaces, settings, monkeypatch):
    """Space A (archived) and space B name one picture; no journal names it. Yields what storage deleted."""
    settings.MANAGED_POSTGRES = True  # the narrow role may not switch session_replication_role
    deleted = []
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append(key), SimpleNamespace(absence_confirmed=True))[1])
    gone, living = spaces
    for space in spaces:
        InventoryProduct.objects.create(makerspace=space, name="Drill", image_key=KEY)
    InventoryProduct.objects.create(makerspace=gone, name="Saw", image_key="inventory/own/saw.png")
    return SimpleNamespace(gone=gone, living=living, deleted=deleted)


def test_the_question_under_one_space_sees_the_row_of_another(probe, shared, settings):
    assert "probe-role" not in probe.failed and "inventory_inventoryproduct" not in probe.failed
    InventoryProduct.objects.filter(makerspace=shared.gone).update(image_key="")
    with tenant_context(shared.gone.pk):
        assert not InventoryProduct._base_manager.filter(image_key=KEY).exists()  # the scope does hide it
        assert held_objects({(settings.PUBLIC_IMAGE_BUCKET, KEY)}) == {(settings.PUBLIC_IMAGE_BUCKET, KEY)}


def test_the_console_purge_keeps_the_picture_of_the_other_space(probe, shared, monkeypatch):
    assert probe_role() == PROBE
    actor = make_superadmin()
    lifecycle.archive(shared.gone, actor)
    bound = []
    record = purge_object_receipts.record_purge_object_receipts
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge.record_purge_object_receipts",
                        lambda *args: (bound.append(current()), record(*args))[1])
    response = authenticated_client(actor).post(
        reverse("admin-space-purge", args=[shared.gone.pk]), {"confirm_slug": shared.gone.slug}, format="json")
    assert response.status_code == 204, response.content
    assert bound[0].scope == {shared.gone.pk}  # or the test proves nothing
    assert not Makerspace.objects.filter(pk=shared.gone.pk).exists()
    assert not TenantPurgeObjectReceipt.objects.filter(object_key__endswith=KEY).exists()
    purge_object_receipts.reconcile_purge_objects(now=timezone.now() + timedelta(days=1), limit=1000)
    assert not [key for key in shared.deleted if key.endswith(KEY)]
    assert "inventory/own/saw.png" in shared.deleted
    assert InventoryProduct.objects.get(makerspace=shared.living).image_key == KEY
