"""A purge or a rollback never deletes a file that another row or import still names (servability-r2 F1)."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from botocore.exceptions import ClientError
from django.db import DatabaseError
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.makerspaces import purge_object_receipts, purge_object_references
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.storage_capabilities.contracts import CapabilityError
from apps.tenant_migration import object_import, object_storage
from apps.tenant_migration.models import TenantImportObject
from apps.tenant_rls.context import Binding, bind, capability_context, current, tenant_context
from tests.purge_store_helpers import StoreClient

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


@pytest.fixture(autouse=True)
def locked(monkeypatch):
    """The SQL of the one deployment-wide lock, instead of a database."""
    sent = []
    cursor = SimpleNamespace(execute=lambda sql, params: sent.append((sql, params)))
    monkeypatch.setattr(purge_object_receipts, "connection", SimpleNamespace(cursor=lambda: nullcontext(cursor)))
    return sent


def test_the_lock_is_taken_before_the_question(monkeypatch, receipts, locked):
    """servability-r3 F3: a question before the lock would still see the rows that the other purge is deleting."""
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: [] if locked else pytest.fail("too early"))
    assert purge_object_receipts.record_purge_object_receipts(7, [], [KEY]) == 2
    (sql, params), = locked
    assert "pg_advisory_xact_lock(" in sql and "7" not in str(params)  # one lock for the whole server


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
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append((bucket, key)), SimpleNamespace(absence_confirmed=True))[1])
    assert purge_object_receipts._reconcile_one.__wrapped__(1, now, held=False) is not held
    assert deleted == ([] if held else [("pictures", KEY)])
    assert row.next_reconcile_at > now and (row.last_reconciled_at is None) is held


@pytest.fixture
def receipts(monkeypatch, buckets):
    """The real receipt functions over one due receipt, with what they write and delete."""
    row = TenantPurgeObjectReceipt(pk=1, storage_endpoint="http://store", bucket="pictures", object_key=KEY,
                                   next_reconcile_at=timezone.now())
    seen = SimpleNamespace(row=row, rows=[row], written=[], deleted=[], stored=set(), old_versions=set())
    due = SimpleNamespace(order_by=lambda *_a: SimpleNamespace(values_list=lambda *_a: [
        (row.pk, row.bucket, row.object_key) for row in seen.rows]))
    locked = SimpleNamespace(filter=lambda **kw: SimpleNamespace(
        first=lambda: next(row for row in seen.rows if row.pk == kw["pk"])))
    monkeypatch.setattr(TenantPurgeObjectReceipt, "save", lambda self, **_kw: None)
    monkeypatch.setattr(TenantPurgeObjectReceipt, "objects", SimpleNamespace(
        bulk_create=seen.written.extend, filter=lambda **_kw: due, select_for_update=lambda **_kw: locked))
    monkeypatch.setattr(purge_object_receipts, "_reconcile_one", purge_object_receipts._reconcile_one.__wrapped__)
    monkeypatch.setattr(purge_object_receipts, "StorageQuotaReservation", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_kw: SimpleNamespace(iterator=lambda: ()))))
    monkeypatch.setattr(purge_object_receipts, "DeploymentRecoveryState", SimpleNamespace(
        Mode=SimpleNamespace(NORMAL="normal"),
        objects=SimpleNamespace(filter=lambda **_kw: SimpleNamespace(exists=lambda: True))))
    monkeypatch.setattr(purge_object_receipts.storage, "_client", lambda: StoreClient(seen.stored, seen.old_versions))
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        seen.deleted.append((bucket, key)), SimpleNamespace(absence_confirmed=True))[1])
    return seen


@pytest.mark.parametrize("scope, capability", [
    (lambda: tenant_context(7), "platform_console"), (lambda: tenant_context([7, 8]), "platform_console"),
    (lambda: capability_context("per_space_restore"), "per_space_restore"), (lambda: bind(None), None)])
def test_the_question_sees_the_rows_of_every_space(monkeypatch, receipts, scope, capability):
    """servability-r3 F1: the console binds a purge to the purged space, which hides the row of another space."""
    asked = []

    def rows(kind, keys):  # what row-level security does: another space's row shows only without a space scope
        binding = current()
        asked.append(binding and binding.capability)
        if binding is None or binding.capability:
            yield from (key for key in keys if (kind, key) == ("public_image", KEY))

    monkeypatch.setattr(purge_object_references, "named_query", rows)
    with scope():
        outer = current()
        assert purge_object_receipts.record_purge_object_receipts(7, [], [KEY]) == 0
        assert purge_object_receipts.reconcile_purge_objects() == 0
        assert current() is outer
    assert set(asked) == {capability} and not receipts.written and not receipts.deleted
    assert receipts.row.last_reconciled_at is None


@pytest.mark.parametrize("repeated, questions", [(True, 1), (False, 101)])
def test_a_repeat_is_asked_once_for_the_whole_batch(monkeypatch, receipts, repeated, questions):
    """servability-r3 F4. Only the first delete of a file asks for it alone as well."""
    now, asked = timezone.now(), []
    receipts.rows[:] = [TenantPurgeObjectReceipt(
        pk=pk, storage_endpoint="http://store", bucket="pictures", object_key=f"{pk}.png", next_reconcile_at=now,
        last_reconciled_at=now if repeated else None) for pk in range(1, 101)]
    monkeypatch.setattr(purge_object_references, "named_query", lambda _kind, keys: asked.append(keys) or ["3.png"])
    assert purge_object_receipts.reconcile_purge_objects(now=now) == 99
    assert len(receipts.deleted) == (0 if repeated else 99) and ("pictures", "3.png") not in receipts.deleted
    assert len(asked) == (questions if repeated else questions - 1)  # 3.png is held already


def test_a_row_that_appears_after_the_batch_question_still_saves_its_file(monkeypatch, receipts):
    answers = iter([[], [KEY]])
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: next(answers))
    assert purge_object_receipts.reconcile_purge_objects() == 0 and not receipts.deleted


def _repeat(receipts, monkeypatch, *, batch_answer=(), later=(KEY,)):
    """One repeat, whose batch answer was given before a restore committed its rows. Returns what was asked."""
    receipts.row.last_reconciled_at = receipts.row.next_reconcile_at
    answers, asked = iter([list(batch_answer), list(later)]), []
    monkeypatch.setattr(purge_object_references, "named_query", lambda _kind, keys: asked.append(keys) or next(answers))
    return asked


def test_a_repeat_leaves_a_file_that_came_back_with_its_row(monkeypatch, receipts):
    """servability-r4 F2: a space restore puts the row back, then the file, after the question for the batch."""
    asked, before = _repeat(receipts, monkeypatch), receipts.row.next_reconcile_at
    receipts.stored.add(("pictures", KEY))
    assert purge_object_receipts.reconcile_purge_objects() == 0 and not receipts.deleted
    assert len(asked) == 2 and receipts.row.next_reconcile_at > before


def test_a_repeat_deletes_bytes_that_nobody_names(monkeypatch, receipts):
    _repeat(receipts, monkeypatch, later=())  # an upload that finished late
    receipts.stored.add(("pictures", KEY))
    assert purge_object_receipts.reconcile_purge_objects() == 1 and receipts.deleted == [("pictures", KEY)]


@pytest.mark.parametrize("old_version, named, deletes", [(False, False, False), (True, False, True), (True, True, False)])
def test_a_repeat_deletes_only_what_is_stored_and_asks_first(monkeypatch, receipts, old_version, named, deletes):
    """With nothing stored nothing is deleted, so a restore that uploads right after the look keeps its file."""
    asked = _repeat(receipts, monkeypatch, later=(KEY,) if named else ())
    receipts.old_versions.update({("pictures", KEY)} if old_version else ())
    assert purge_object_receipts.reconcile_purge_objects() == int(not named)
    assert len(asked) == 1 + old_version and bool(receipts.deleted) is deletes


@pytest.mark.parametrize("later_fails", [False, True])
def test_one_bad_receipt_never_stops_the_rest(monkeypatch, receipts, later_fails):
    """The oldest receipt comes first in every run, so an error that ends the run would starve all the others."""
    now, real = timezone.now(), purge_object_receipts._reconcile_one
    refused, update = Mock(side_effect=DatabaseError), Mock(side_effect=DatabaseError if later_fails else None)
    receipts.rows[:] = [TenantPurgeObjectReceipt(
        pk=pk, storage_endpoint="http://store", bucket="pictures", object_key=f"{pk}.png", next_reconcile_at=now)
        for pk in (1, 2, 3)]
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: [])
    monkeypatch.setattr(purge_object_receipts, "_reconcile_one", lambda pk, *args, **kw: (
        refused() if pk == 2 else real(pk, *args, **kw)))
    monkeypatch.setattr(purge_object_receipts, "transaction", SimpleNamespace(atomic=nullcontext))
    due = TenantPurgeObjectReceipt.objects.filter()
    monkeypatch.setattr(TenantPurgeObjectReceipt.objects, "filter", lambda **kw: (
        SimpleNamespace(update=update) if kw == {"pk": 2} else due))
    assert purge_object_receipts.reconcile_purge_objects(now=now) == 2
    assert receipts.deleted == [("pictures", "1.png"), ("pictures", "3.png")]
    update.assert_called_once_with(next_reconcile_at=now + timedelta(hours=1))


def test_a_fenced_attempt_still_stops_the_run(monkeypatch, receipts):
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: [])
    monkeypatch.setattr(purge_object_receipts, "_reconcile_one",
                        Mock(side_effect=CapabilityError("storage_attempt_fenced")))
    with pytest.raises(CapabilityError):
        purge_object_receipts.reconcile_purge_objects()


def test_a_store_that_does_not_answer_clearly_deletes_nothing(monkeypatch, receipts):
    asked = _repeat(receipts, monkeypatch)
    refused = ClientError({"Error": {"Code": "403"}, "ResponseMetadata": {"HTTPStatusCode": 403}}, "HeadObject")
    monkeypatch.setattr(StoreClient, "head_object", Mock(side_effect=refused))
    assert purge_object_receipts.reconcile_purge_objects() == 0
    assert len(asked) == 1 and not receipts.deleted


def test_no_answer_never_means_that_a_file_is_free(monkeypatch, receipts):
    """A binding that names neither a space nor a capability hides every row."""
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: pytest.fail("asked without the rows"))
    before = receipts.row.next_reconcile_at
    with bind(Binding(label="broken")):
        with pytest.raises(purge_object_references.ObjectUseUnknown):
            purge_object_receipts.record_purge_object_receipts(7, [], [KEY])
        assert purge_object_receipts.reconcile_purge_objects() == 0
    assert not receipts.written and not receipts.deleted
    assert receipts.row.next_reconcile_at == before  # still due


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
