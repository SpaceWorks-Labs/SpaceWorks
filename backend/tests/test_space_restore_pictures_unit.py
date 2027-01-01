"""aud-security r5 R1: a restore of one space leaves people's pictures as their accounts have them, without a database.

Outside ``tests/backup`` on purpose: the fixture of that folder needs ``os.O_NOFOLLOW``, so nothing there runs on Windows.
"""

from unittest.mock import create_autospec
import hashlib
import json
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.backup import (space_restore_leftovers as leftovers, space_restore_objects as objects,
                         space_restore_pictures as pictures, storage)
from apps.backup.archive_objects import capture_objects
from apps.backup.archive_pictures import capture_space_objects
from apps.backup.space_restore_plan import SpaceArchive
from apps.makerspaces import account_profile_purge, purge_object_references
from apps.tenant_migration import object_storage

VERSIONED = {"private": "versioned", "public_image": "versioned"}


@pytest.fixture
def store(monkeypatch, settings):
    """The object store as a dict of (bucket kind, key) to bytes; the real copy, compare and delete steps run on it."""
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    kinds, held = {"files": "private", "pictures": "public_image"}, {}

    def download(bucket, key, destination, *, versioned):
        if (kinds[bucket], key) not in held:
            raise storage.BackupObjectMissing("Storage object was not found.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(held[kinds[bucket], key])
        return {"key": key, "size": 1, "sha256": hashlib.sha256(held[kinds[bucket], key]).hexdigest()}

    monkeypatch.setattr(storage, "download_object", download)
    monkeypatch.setattr(object_storage, "object_exists", lambda kind, key: (kind, key) in held)
    monkeypatch.setattr(object_storage, "digest_object",
                        lambda kind, key: (1, hashlib.sha256(held[kind, key]).hexdigest()))
    monkeypatch.setattr(object_storage, "upload_staged",
                        lambda key, path: held.__setitem__(("private", key), path.read_bytes()))
    monkeypatch.setattr(object_storage, "copy_from_staging",
                        lambda staging, kind, key, _type="": held.__setitem__((kind, key), held["private", staging]))
    monkeypatch.setattr(object_storage, "delete_object", lambda kind, key: held.pop((kind, key), None))
    return held


def _named(monkeypatch, *pairs):
    monkeypatch.setattr(purge_object_references, "named_query",
                        lambda kind, keys: [key for key in keys if (kind, key) in pairs])


def test_a_file_that_another_row_names_is_never_deleted(monkeypatch, store):
    mine, account = ("public_image", "inventory/1/drill.png"), ("public_image", "member/1/new.png")
    store.update({mine: b"a", account: b"b"})
    _named(monkeypatch, account)
    counts, failed = objects.delete_unreferenced({mine, account}, set())
    assert (counts, failed) == ({"objects_deleted": 1, "object_deletes_failed": 0}, set())
    assert set(store) == {account}


def _archive(root, monkeypatch, store):
    """The space's files as the real copy step writes them; Ann's picture went while the copy waited."""
    facts = {"makerspace_id": 1, "module_key": ""}
    rows = [{"pk": 1, "fields": {"avatar_key": "account/1/gone.png"}},
            {"pk": 2, "fields": {"avatar_key": "account/2/kept.png"}}]
    (root / "tenant").mkdir()
    (root / "tenant" / "makerspaces_memberprofile.json").write_text(json.dumps(rows), encoding="utf-8")
    store["public_image", "account/2/kept.png"] = b"bob"
    manifest, missing = capture_space_objects(
        root, {"private": {}, "public_image": {row["fields"]["avatar_key"]: facts for row in rows}}, VERSIONED,
        capture_objects, [])
    (root / "manifest.json").write_text(json.dumps({
        "scope": "makerspace", "makerspace_id": 1, "storage": {"objects": manifest, "missing_pictures": missing},
    }), encoding="utf-8")
    monkeypatch.setattr(objects, "left_out_files", lambda _archive: set())
    return SpaceArchive(root)


def test_an_archive_with_a_missing_picture_can_be_restored(monkeypatch, store, tmp_path):
    archive = _archive(tmp_path, monkeypatch, store)
    assert [row["fields"]["avatar_key"] for row in archive.rows("makerspaces.MemberProfile")] == ["", "account/2/kept.png"]
    objects.validate_archive_objects(archive)
    store.clear()
    kept = ("public_image", "account/2/kept.png")
    report = objects.restore_objects(archive, "op", allowed_keys={kept})
    assert (report["objects_restored"], report["archived"]) == (1, {kept})
    assert store == {kept: b"bob"}


def test_a_picture_no_row_names_any_more_is_not_uploaded(monkeypatch, store, tmp_path):
    archive = _archive(tmp_path, monkeypatch, store)
    store.clear()
    assert objects.restore_objects(archive, "op", allowed_keys=set())["archived"] == set()
    assert store == {}


class _Live(list):
    """The live rows of one type; the module asks for some columns and reads them in blocks."""

    def values(self, *names):
        return _Live({name: row.get(name) for name in names} for row in self)

    def iterator(self, chunk_size):
        return iter(self)


def test_a_file_at_its_deadline_or_in_clean_up_does_not_stop_the_others(monkeypatch):
    """aud-security r6 R1: such a file is not uploaded and raises nothing; one whose retention ended is not wanted."""
    from apps.makerspaces.models import Makerspace

    past, sha = timezone.now() - timedelta(minutes=1), "a" * 64
    status, over = "object_retention_state__status", "object_retention_state__object_expired_at"
    live = {
        "evidence.EvidencePhoto": [
            {"object_key": "evidence/live"}, {"object_key": "evidence/going", status: "expiring"},
            {"object_key": "evidence/over", status: "expired", over: past},
            {"object_key": "evidence/refused", status: "unusable"}],
        "events.SubmissionAsset": [
            {"object_key": "event/late", "state": "ready", "expires_at": past, "actual_bytes": 1, "sha256": sha},
            {"object_key": "event/good", "state": "ready", "actual_bytes": 1, "sha256": sha}]}
    monkeypatch.setattr(objects, "live_queryset", lambda label, _space: _Live(live.get(label, ())))
    monkeypatch.setattr(Makerspace, "objects", SimpleNamespace(filter=lambda **_query: "the space"))
    monkeypatch.setattr(objects, "collect_model_objects", lambda rows, _model, result: result["public_image"].update(
        {"makerspace/1/logo.png": {}} if rows == "the space" else {}))
    wanted, resting = objects.named_files(1)
    assert wanted == {("private", "evidence/live"), ("private", "event/good"), ("public_image", "makerspace/1/logo.png")}
    assert resting == {("private", "evidence/going"), ("private", "evidence/refused"), ("private", "event/late")}


class _Operations:
    """The part of ``Op.objects`` that keeps the list."""

    def __init__(self):
        self.saved = None

    def filter(self, **_query):
        return self

    def update(self, files_to_delete):
        self.saved = files_to_delete


def test_a_retry_deletes_the_files_of_removed_rows_and_keeps_an_account_s(monkeypatch, store):
    """aud-security r6 R2: the first copy failed, so the list saved with the rows is all that names these files."""
    request, avatar, stuck = ("private", "request/1/id.pdf"), ("public_image", "account/1/me.png"), ("private", "request/2/x")
    store.update({request: b"a", avatar: b"b", stuck: b"c"})
    _named(monkeypatch, avatar)
    delete = object_storage.delete_object

    def storage_down_for_one(kind, key):
        if (kind, key) == stuck:
            raise object_storage.TenantObjectStorageError("offline")
        delete(kind, key)

    monkeypatch.setattr(object_storage, "delete_object", storage_down_for_one)
    monkeypatch.setattr(leftovers, "named_files", lambda _pk: (set(), set()))
    operations = _Operations()
    monkeypatch.setattr(leftovers, "Op", SimpleNamespace(objects=operations))
    op = SimpleNamespace(pk="op", makerspace_id=1, files_to_delete=leftovers.as_list({request, avatar, stuck}))
    assert leftovers.delete_files_of_removed_rows(op) == {"objects_deleted": 1, "object_deletes_failed": 1}
    assert set(store) == {avatar, stuck}
    assert operations.saved == op.files_to_delete == [list(stuck)]


class _Rows:
    """The part of a queryset that the module uses, over plain dicts; the filters asked for are kept."""

    def __init__(self, rows, asked=None):
        self.rows, self.asked = rows, [] if asked is None else asked

    def filter(self, **query):
        self.asked.append(query)
        wanted = query.get("pk__in", query.get("image_key__in", query.get("user_id__in")))
        name = next((name.removesuffix("__in") for name in query if name.endswith("__in")), None)
        return _Rows([row for row in self.rows if name is None or row[name] in wanted], self.asked)

    def exclude(self, **query):
        return _Rows([row for row in self.rows if any(row[name] != value for name, value in query.items())], self.asked)

    def select_for_update(self):
        return self

    def order_by(self, *_names):
        return self

    def values_list(self, *names, flat=False):
        return [row[names[0]] if flat else tuple(row[name] for name in names) for row in self.rows]

    def update(self, **values):
        for row in self.rows:
            row.update(values)
        return len(self.rows)


def _model(name, rows):
    return SimpleNamespace(**{name: _Rows(rows)})


def test_each_restored_row_shows_the_account_s_present_picture(monkeypatch):
    rows = [{"pk": pk, "membership__user_id": user, "avatar_key": "old.png"}
            for pk, user in ((1, "changed"), (2, "removed"), (3, "same"), (4, "no account profile"))]
    accounts = [{"user_id": "changed", "avatar_key": "new.png"}, {"user_id": "removed", "avatar_key": ""},
                {"user_id": "same", "avatar_key": "old.png"}]
    monkeypatch.setattr(pictures, "MemberProfile", _model("_base_manager", rows))
    monkeypatch.setattr(pictures, "AccountProfile", _model("objects", accounts))
    assert pictures._avatars.__wrapped__(7) == 2
    assert [row["avatar_key"] for row in rows] == ["new.png", "", "old.png", "old.png"]
    assert [("updated_at" in row) for row in rows] == [True, True, False, False]
    assert pictures.MemberProfile._base_manager.asked[0] == {"membership__makerspace_id": 7}


def test_an_old_project_row_forgets_only_a_picture_that_is_gone(monkeypatch, store):
    rows = [{"pk": pk, "image_key": key} for pk, key in enumerate(("shown.png", "removed.png", "unmerged.png", ""))]
    store["public_image", "unmerged.png"] = b"x"
    monkeypatch.setattr(pictures, "MemberProject", _model("_base_manager", rows))
    monkeypatch.setattr(account_profile_purge, "without_account_held", lambda keys: [k for k in keys if k != "shown.png"])
    assert pictures._project_pictures(7) == 1
    assert [row["image_key"] for row in rows] == ["shown.png", "", "unmerged.png", ""]


@pytest.mark.parametrize("retry", [False, True])
def test_the_runner_sets_the_rows_right_before_it_uploads_and_deletes_last(monkeypatch, retry):
    """The order is the rule: a wrong name must not be uploaded, and the deletion asks the rows again."""
    from apps.backup import (space_restore_apply, space_restore_payment_notice, space_restore_preview, space_restore_runner as runner,
                             space_restore_staging, station_revocation)
    from apps.data_export import loan_context_integrity
    from apps.makerspaces import loan_context_generations
    from apps.tenant_migration import gate_runtime, source_gate

    before, named = {("private", "before")}, {("public_image", "named.png")}
    steps, saved = [], []
    done = {"objects_restored": 1, "archived": {("public_image", "named.png")}}
    monkeypatch.setattr(source_gate, "quiesced_snapshot", lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(gate_runtime, "http_boundary_tenant_write", lambda _pk: nullcontext())
    monkeypatch.setattr(space_restore_staging, "opened_space_archive", lambda *_a: nullcontext(object()))
    state = SimpleNamespace(mode="normal", active_restore_id=None)
    monkeypatch.setattr(runner, "DeploymentRecoveryState",
                        SimpleNamespace(load=lambda: state, Mode=SimpleNamespace(NORMAL="normal")))
    monkeypatch.setattr(runner, "lock_makerspace", create_autospec(runner.lock_makerspace, side_effect=lambda *_a, **_k: SimpleNamespace(pk=7)))
    monkeypatch.setattr(runner, "_progress", lambda *_a, **fields: saved.append(fields) or True)
    monkeypatch.setattr(runner, "_files_to_go_without", lambda op, archive: ((), 0))  # no files are damaged
    monkeypatch.setattr(runner, "require_still_there", lambda archive, tolerated: None)
    monkeypatch.setattr(space_restore_preview, "live_fingerprint", lambda _space: "same")
    monkeypatch.setattr(space_restore_preview, "rows_after_restore_point", lambda *_a: [])
    monkeypatch.setattr(space_restore_apply, "apply_space_restore",
                        lambda makerspace, archive, *, spare=None: steps.append("rows") or {})
    monkeypatch.setattr(loan_context_integrity, "validate_loan_context_import", lambda _pk: None)
    monkeypatch.setattr(loan_context_generations, "rotate", lambda _space, *_rest: None)
    monkeypatch.setattr(station_revocation, "revoke_station_credentials", lambda **_k: 0)
    monkeypatch.setattr(space_restore_payment_notice, "account_before", lambda _space: None)
    monkeypatch.setattr(space_restore_payment_notice, "tell_after_restore", lambda *_a: None)
    monkeypatch.setattr(pictures, "follow_account_pictures", lambda _pk: steps.append("pictures") or 2)
    monkeypatch.setattr(objects, "named_files", lambda _pk: (named, before))
    monkeypatch.setattr(objects, "referenced_keys", lambda _pk: named)
    monkeypatch.setattr(objects, "restore_objects",
                        lambda *_a, allowed_keys, **_more: steps.append(("upload", allowed_keys)) or dict(done))
    monkeypatch.setattr(leftovers, "delete_files_of_removed_rows", lambda op, uploaded=None: steps.append(
        ("delete", op.files_to_delete, uploaded)) or {"objects_deleted": 1})
    op = SimpleNamespace(pk="op", makerspace=SimpleNamespace(pk=7), makerspace_id=7, archive=None, confirmed_by=None,
                         preview_fingerprint="same", snapshot_at=None, report={}, files_to_delete=[["private", "before"]], safety_archive=SimpleNamespace(manifest={}))
    if retry:
        assert runner._retry_object_copy(op) == {"objects_restored": 1, "objects_deleted": 1}
        assert steps == ["pictures", ("upload", named), ("delete", [["private", "before"]], named)]
    else:
        op.files_to_delete = []
        assert runner._apply_and_restore_objects(op)["account_pictures_followed"] == 2
        assert steps == ["rows", "pictures", ("upload", named), ("delete", [["private", "before"]], named)]
        assert saved[-1]["files_to_delete"] == [["private", "before"]]
        assert "before" not in str(saved[-1]["report"])  # people read the report
