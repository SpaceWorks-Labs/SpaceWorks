"""A person's picture is remembered until storage has really deleted it (servability-r4 L1). No database."""
from unittest.mock import create_autospec
import ast
import contextlib
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import profile_photo_storage
from apps.makerspaces import profile_images, purge_object_receipts, purge_object_references
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from tests.makerspaces.file_delete_scan import APPS_DIR
from tests.purge_store_helpers import StoreClient

FACE, PICTURE = "account/3/profile/face", "account/3/picture.png"
# Every function that takes the last row naming a picture of a person, and leaves the delete to a call that only logs.
FORGETS_A_PICTURE = {
    "accounts/profile_photo_storage.py": ("finalize", "remove"),
    "card_designs/cutouts.py": ("run", "release_deleted"),
    "card_designs/photos.py": ("attach_bytes", "remove"),
    "makerspaces/account_profile_purge.py": ("purge_account_profile", "release_unnamed"),
    "makerspaces/member_card_storage.py": ("_attach_upload", "replace_photo_bytes", "delete_photo"),
    "makerspaces/profile_images.py": ("_release",),
}


@pytest.fixture
def written(monkeypatch, settings):
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    settings.AWS_S3_ENDPOINT_URL = "http://store"
    rows = []
    monkeypatch.setattr(TenantPurgeObjectReceipt, "objects", SimpleNamespace(bulk_create=rows.extend))
    return rows


@pytest.fixture
def after_commit(monkeypatch):
    """The callbacks of the transaction; nothing here runs them unless the test does."""
    calls = []
    for module in (profile_images, profile_photo_storage):
        monkeypatch.setattr(module, "transaction", SimpleNamespace(on_commit=lambda call, **_kw: calls.append(call)))
    return calls


def test_a_refused_delete_of_a_profile_picture_leaves_a_receipt(monkeypatch, written, after_commit):
    monkeypatch.setattr(profile_images.public_image_storage, "delete_object", lambda _key: False)
    profile_images._release(PICTURE)
    row, = written  # before the commit, so it exists exactly when the row that named the picture is gone
    assert (row.bucket, row.object_key, row.source_makerspace_id_snapshot) == ("pictures", PICTURE, 0)
    assert row.next_reconcile_at > timezone.now()  # the caller tries first and gives the quota back
    after_commit[0]()
    assert written == [row]


def test_a_removed_face_photo_leaves_a_receipt(monkeypatch, written, after_commit):
    photo = SimpleNamespace(object_key=FACE, delete=lambda: None)
    monkeypatch.setattr(profile_photo_storage, "AccountProfilePhoto", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(filter=lambda **_kw: SimpleNamespace(first=lambda: photo)))))
    assert profile_photo_storage.remove.__wrapped__(SimpleNamespace(pk=3), audit_removal=False)
    assert [(row.bucket, row.object_key) for row in written] == [("files", FACE)] and len(after_commit) == 1


def test_no_key_no_receipt(written):
    purge_object_receipts.record_released_files("", None)
    assert not written


@pytest.mark.parametrize("answer, named, ends", [("gone", False, True), ("refused", False, False), ("gone", True, False)])
def test_the_sweep_tries_until_the_picture_is_gone(monkeypatch, written, answer, named, ends):
    purge_object_receipts.record_released_files(FACE)
    (row,), changed = written, set()
    now, tried = row.next_reconcile_at, []
    # A real `delete()` would need a database and fail here; on PostgreSQL a trigger refuses it.
    monkeypatch.setattr(TenantPurgeObjectReceipt, "save", lambda self, *, update_fields: changed.update(update_fields))
    found = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(first=lambda: row))
    monkeypatch.setattr(TenantPurgeObjectReceipt, "objects", SimpleNamespace(select_for_update=lambda **_kw: found))
    monkeypatch.setattr(purge_object_references, "named_query", lambda _kind, keys: list(keys) if named else [])
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        tried.append((bucket, key)), SimpleNamespace(absence_confirmed=answer == "gone"))[1])
    assert purge_object_receipts._reconcile_one.__wrapped__(1, now, held=False) is ends
    assert tried == ([] if named else [("files", FACE)])
    assert changed <= {"next_reconcile_at", "last_reconciled_at"}  # all that the trigger of migration 0167 allows
    assert (row.next_reconcile_at == purge_object_receipts.DONE) is ends  # or it is asked or tried again later
    assert row.next_reconcile_at > now and (row.last_reconciled_at == now) is ends


@pytest.mark.parametrize("call", ["face", "picture"])
def test_a_released_key_is_never_taken_again(monkeypatch, settings, call):
    """An old upload link still works for a while. The new row and the sweep's delete of that key would race."""
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    released = {("files", FACE), ("pictures", PICTURE)}
    monkeypatch.setattr(TenantPurgeObjectReceipt, "objects", SimpleNamespace(filter=lambda **kw: SimpleNamespace(
        exists=lambda: (kw["bucket"], kw["object_key"]) in released)))
    locked = SimpleNamespace(select_for_update=lambda: SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(first=lambda: None), get=lambda **_kw: holder),
        filter=lambda **_kw: SimpleNamespace(first=lambda: None))
    monkeypatch.setattr("apps.makerspaces.storage_reservations.object_operation",
                        lambda *_args, **_kw: contextlib.nullcontext(True))
    holder = type("Holder", (), {"objects": locked, "pk": 3, "user": None, "avatar_key": ""})()
    monkeypatch.setattr(profile_photo_storage, "AccountProfilePhoto", SimpleNamespace(objects=locked))
    monkeypatch.setattr("apps.accounts.account_obligations.lock_obligation_owner", lambda user: user)
    monkeypatch.setattr(profile_photo_storage.storage, "object_size", lambda _key: pytest.fail("went on"))
    monkeypatch.setattr(profile_images.public_image_storage, "object_size", lambda _key: 5)
    monkeypatch.setattr(profile_images, "_lock_spaces", create_autospec(profile_images._lock_spaces, return_value=None))
    monkeypatch.setattr(profile_images.public_image_storage, "public_image_key_in_use", lambda *_args, **_kw: False)
    with pytest.raises(ValidationError, match="Upload not found"):
        if call == "face":
            profile_photo_storage.finalize(SimpleNamespace(pk=3), object_key=FACE, consent=True)
        else:
            profile_images._swap(holder, holder, "avatar_key", PICTURE)


@pytest.mark.parametrize("file, functions", FORGETS_A_PICTURE.items())
def test_every_function_that_forgets_a_picture_writes_one(file, functions):
    tree = ast.parse((APPS_DIR / file).read_text(encoding="utf-8"))
    found = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    for name in functions:
        called = {getattr(part.func, "id", getattr(part.func, "attr", "")) for part in ast.walk(found[name])
                  if isinstance(part, ast.Call)}
        through = file.endswith("account_profile_purge.py") and "_release" in called
        assert "record_released_files" in called or through, f"{file}::{name}"
