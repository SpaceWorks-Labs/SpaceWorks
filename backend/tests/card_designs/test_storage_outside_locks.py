"""Pictures are stored with no space lock held, and a file that no row names after a rollback is still deleted."""
from uuid import uuid4

import pytest
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.card_designs import assets, org_default_home, templates_files
from apps.card_designs.models import CardDesignAsset
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_receipts import DONE
from tests.l3_local.helpers import card_space, manager

pytestmark = pytest.mark.django_db(transaction=True)


def _asset(space, actor, *, ready=False):
    asset_id = uuid4()
    return CardDesignAsset.objects.create(
        asset_id=asset_id, makerspace=space, kind="image", content_type="image/png", uploaded_by=actor, ready=ready,
        object_key=f"card-assets/{space.pk}/{asset_id.hex}", size_bytes=3, sha256="0" * 64, width_px=1, height_px=1,
        mean_colour="#808080")


def _claim(key):
    return TenantPurgeObjectReceipt.objects.get(object_key=key)


def _no_transaction(key, data, content_type):
    assert not transaction.get_connection().in_atomic_block
    return len(data)


@pytest.fixture
def upload(monkeypatch):
    monkeypatch.setattr(assets, "take_staging", lambda key, limit: b"staged")
    monkeypatch.setattr(assets, "normalise", lambda data, max_edge: (b"png", 1, 1, "#808080"))
    monkeypatch.setattr(assets, "put_bytes", _no_transaction)
    monkeypatch.setattr("apps.card_designs.storage.delete_quietly", lambda key: None)


def test_a_finished_artwork_upload_keeps_its_file(upload):
    space = card_space("sol-asset")
    actor = manager(space)
    row = _asset(space, actor)
    assert assets.finalize(actor, space, row.asset_id).ready
    assert _claim(row.object_key).next_reconcile_at == DONE


def test_a_refused_artwork_upload_leaves_its_file_to_the_sweep(upload, monkeypatch):
    space = card_space("sol-refused")
    actor = manager(space)
    row = _asset(space, actor)

    def full(*_args, **_kwargs):
        raise ValidationError("full")
    monkeypatch.setattr(assets, "charge_upload", full)
    with pytest.raises(ValidationError):
        assets.finalize(actor, space, row.asset_id)
    row.refresh_from_db()
    assert not row.ready and _claim(row.object_key).next_reconcile_at != DONE


@pytest.mark.parametrize("undone", (False, True))
def test_a_moved_picture_is_kept_or_left_to_the_sweep(monkeypatch, undone):
    source, target = card_space(f"sol-from-{undone}"), card_space(f"sol-to-{undone}")
    asset, stored = _asset(source, manager(source), ready=True), []
    monkeypatch.setattr(org_default_home, "get_bytes", lambda key: b"png")
    monkeypatch.setattr(org_default_home, "put_bytes", lambda key, data, kind: stored.append(key))
    monkeypatch.setattr(org_default_home, "delete_quietly", lambda key: None)
    with transaction.atomic():
        lock_makerspaces((source.pk, target.pk), role="write", serialize=True, pii_tenants=())  # as `rehome` does
        org_default_home._carry(asset, source, target, shared=False, purging=False)
        transaction.set_rollback(undone)
    asset.refresh_from_db()
    assert (asset.object_key == stored[0]) is not undone
    assert (_claim(stored[0]).next_reconcile_at == DONE) is not undone


def test_an_import_stores_its_images_without_a_lock_and_cleans_up_when_refused_afterwards(monkeypatch):
    space = card_space("sol-import")
    actor, tries, gone = manager(space), [], []
    image = {"asset_id": uuid4(), "kind": "image", "key": f"card-assets/{space.pk}/one", "png": b"png",
             "size": (1, 1), "mean": "#808080"}
    monkeypatch.setattr(templates_files, "_check_file", lambda value: [])
    monkeypatch.setattr(templates_files, "_images", lambda space, files: {"ref:1": image})
    monkeypatch.setattr(templates_files, "put_bytes", _no_transaction)
    monkeypatch.setattr(templates_files, "delete_quietly", gone.append)

    def rows(*_args):
        tries.append(1)
        if len(tries) == 2:
            raise ValidationError("the last free template was taken")
    monkeypatch.setattr(templates_files, "_import_rows", rows)
    with pytest.raises(ValidationError):
        templates_files.import_file(actor, space, {})
    assert gone == [] and _claim(image["key"]).next_reconcile_at != DONE
    templates_files.import_file(actor, space, {})
    claims = TenantPurgeObjectReceipt.objects.filter(object_key=image["key"]).values_list("next_reconcile_at", flat=True)
    assert set(claims) == {DONE}
