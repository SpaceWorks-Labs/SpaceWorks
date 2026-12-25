"""A purge or a rollback never deletes a file that another row or import still names (servability-r2 F1)."""
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import UUID

import pytest
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.makerspaces import purge_object_receipts, purge_object_references
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.tenant_migration import object_import, object_storage
from apps.tenant_migration.models import TenantImportObject

KEY = "makerspace/source/logo.png"


@pytest.fixture
def buckets(settings):
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    settings.AWS_S3_ENDPOINT_URL = "http://store"


@pytest.fixture
def named(monkeypatch, buckets):
    """The (bucket kind, key) pairs that rows name; the real matching runs on top."""
    pairs = set()
    monkeypatch.setattr(purge_object_references, "named_query",
                        lambda kind, keys: [key for key in keys if (kind, key) in pairs])
    return pairs


def test_the_query_asks_every_kind_of_living_row_and_no_deletion_journal():
    private = str(purge_object_references.named_query("private", [KEY]).query)
    public = str(purge_object_references.named_query("public_image", [KEY]).query)
    for table in ("evidence_evidencephoto", "machines_machinedocument", "tenant_migration_tenantimportobject"):
        assert table in private
    for table in ("inventory_inventoryproduct", "makerspaces_makerspace", "makerspaces_accountprofile",
                  "payments_sponsor", "shop_shopproduct", "tenant_migration_tenantimportobject"):
        assert table in public
    for journal in ("tenantpurgeobjectreceipt", "evidenceabandoneduploadreceipt", "storagequotareservation",
                    "restorerollbackobject", "publicpageobjectcleanup"):
        assert journal not in private + public


def test_a_staged_copy_is_kept_with_its_final_file(named):
    named |= {("public_image", KEY), ("private", "evidence/1/a")}
    kept = {("pictures", KEY), ("pictures", f"staging/{KEY}"), ("files", f"staging/public-images/{KEY}"),
            ("files", "evidence/1/a"), ("files", "staging/evidence/1/a")}
    gone = {("files", KEY), ("pictures", "evidence/1/a"), ("files", "evidence/1/b")}
    assert purge_object_references.held_objects(kept | gone) == kept


def test_no_receipt_is_written_for_a_file_somebody_else_names(named, monkeypatch):
    named.add(("public_image", KEY))
    written = []
    monkeypatch.setattr(purge_object_receipts, "StorageQuotaReservation",
                        SimpleNamespace(objects=SimpleNamespace(filter=lambda **_kw: SimpleNamespace(iterator=lambda: ()))))
    monkeypatch.setattr(TenantPurgeObjectReceipt, "objects", SimpleNamespace(bulk_create=written.extend))
    assert purge_object_receipts.record_purge_object_receipts(7, ["evidence/1/a"], [KEY, "own.png"]) == 3
    assert {(row.bucket, row.object_key) for row in written} == {
        ("files", "evidence/1/a"), ("pictures", "own.png"), ("pictures", "staging/own.png")}


@pytest.mark.parametrize("held", [True, False])
def test_every_retry_asks_again_before_it_deletes(named, monkeypatch, held):
    if held:
        named.add(("public_image", KEY))
    now, deleted = timezone.now(), []
    row = TenantPurgeObjectReceipt(pk=1, storage_endpoint="http://store", bucket="pictures", object_key=KEY,
                                   next_reconcile_at=now)
    monkeypatch.setattr(TenantPurgeObjectReceipt, "save", lambda self, **_kw: None)
    found = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(first=lambda: row))
    monkeypatch.setattr(TenantPurgeObjectReceipt, "objects", SimpleNamespace(select_for_update=lambda **_kw: found))
    monkeypatch.setattr(purge_object_receipts.storage, "_client", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append((bucket, key)), SimpleNamespace(absence_confirmed=True))[1])
    assert purge_object_receipts._reconcile_one.__wrapped__(1, now) is not held
    assert deleted == ([] if held else [("pictures", KEY)])
    assert row.next_reconcile_at > now and (row.last_reconciled_at is None) is held


def _rows_only_in(monkeypatch, *tables):
    """Every EXISTS query answers yes for these tables and no for all others."""
    asked = []

    def exists(queryset):
        asked.append(str(queryset.query))
        return queryset.model._meta.db_table in tables

    monkeypatch.setattr(QuerySet, "exists", exists)
    return asked


@pytest.mark.parametrize("kind, table", [
    ("public_image", "tenant_migration_tenantimportobject"), ("private", "tenant_migration_tenantimportobject"),
    ("private", "evidence_evidencephoto")])
def test_a_key_of_another_import_is_taken_although_its_file_is_gone(monkeypatch, kind, table):
    asked = _rows_only_in(monkeypatch, table)
    monkeypatch.setattr(object_storage, "object_exists", lambda *_args: False)
    monkeypatch.setattr(object_storage, "_receipt_reserved", lambda *_args: False)
    assert object_storage._occupied(kind, KEY) is True
    assert "rolled_back" not in "".join(asked)  # any state counts


def test_a_free_key_is_kept(monkeypatch):
    _rows_only_in(monkeypatch)
    monkeypatch.setattr(object_storage, "object_exists", lambda *_args: False)
    monkeypatch.setattr(object_storage, "_receipt_reserved", lambda *_args: False)
    assert object_storage.choose_target_key("public_image", KEY, "job") == (KEY, False)


@pytest.mark.parametrize("shared", [True, False])
def test_a_repeated_rollback_leaves_the_file_of_the_next_import(monkeypatch, shared):
    _rows_only_in(monkeypatch, *(["tenant_migration_tenantimportobject"] if shared else []))
    deleted = []
    monkeypatch.setattr(object_storage, "delete_object", lambda kind, key: deleted.append((kind, key)))
    monkeypatch.setattr(QuerySet, "update", lambda self, **_kw: 1)
    monkeypatch.setattr(object_import, "_audit_rolled_back", lambda *_args: None)
    monkeypatch.setattr(object_import, "transaction", SimpleNamespace(atomic=nullcontext))
    row = TenantImportObject(pk=1, job_id=UUID(int=1), bucket_kind="public_image", target_key=KEY, staging_key="stage",
                             state="verified")
    job = SimpleNamespace(target_makerspace_id=None, import_objects=SimpleNamespace(
        exclude=lambda **_kw: SimpleNamespace(order_by=lambda _field: [row])))
    assert object_import.rollback_import_objects(job) == 1
    assert deleted == ([] if shared else [("public_image", KEY)]) + [("private", "stage")]
