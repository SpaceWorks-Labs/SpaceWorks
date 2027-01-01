"""A picture its owner changes during a move is named and left empty; any other missing file stops it (B08-r3 F5).

No database: the storage, the key collectors and the profile query are stubs.
"""
import csv
import json
from types import SimpleNamespace

import pytest

from apps.backup import storage
from apps.tenant_migration import missing_pictures, object_export
from apps.tenant_migration.archive_stream import PORTABLE_DATASETS

GONE, KEPT, LOGO = "account/1/old.png", "account/2/kept.png", "logos/space.png"
PROJECT = "member/1/lamp.png"
MODES = {"private": "versioned", "public_image": "versioned"}


@pytest.fixture
def space(monkeypatch, tmp_path):
    asked = []

    def collect_public(_space, **options):
        asked.append(options)
        return [LOGO, GONE, KEPT, PROJECT]

    monkeypatch.setattr(object_export, "collect_private_object_keys", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(object_export, "collect_public_image_keys", collect_public)
    monkeypatch.setattr(object_export, "retention_object_states", lambda _space: {})
    monkeypatch.setattr(object_export, "space_pictures", lambda _pk: {GONE, KEPT, PROJECT})
    rows = tmp_path / PORTABLE_DATASETS["makerspaces.MemberProfile"].path
    rows.parent.mkdir(parents=True)
    rows.write_text(f'id,bio,avatar_key\r\n1,"Two\nlines",{GONE}\r\n2,,{KEPT}\r\n', encoding="utf-8", newline="")
    projects = tmp_path / PORTABLE_DATASETS["makerspaces.MemberProject"].path
    projects.write_text(f"id,image_key\r\n3,{PROJECT}\r\n", encoding="utf-8", newline="")
    return SimpleNamespace(pk=5, root=tmp_path, rows=rows, projects=projects, asked=asked)


def _storage(monkeypatch, absent, error=storage.BackupObjectMissing):
    copied = []

    def download(_bucket, key, _destination, **_kwargs):
        if key == absent:
            raise error("Storage object was not found.")
        copied.append(key)
        return {"size": 1, "sha256": "a" * 64, "version_id": "1"}

    monkeypatch.setattr(object_export.storage, "download_object", download)
    return copied


def test_a_picture_that_went_is_named_and_left_empty(monkeypatch, space):
    copied = _storage(monkeypatch, GONE)
    records = object_export.capture_tenant_objects(space.root, space, MODES)
    assert [record["source_key"] for record in records] == [KEPT, LOGO, PROJECT]
    assert copied == [KEPT, PROJECT, LOGO]  # pictures first: the shorter they wait, the fewer have gone
    assert space.asked == [{"include_coordination": False, "account_held": True}]
    assert json.loads((space.root / missing_pictures.MEMBER).read_text(encoding="utf-8")) == [
        {"bucket_kind": "public_image", "key": GONE, "reason": "picture no longer there"}]
    with space.rows.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == [
            {"id": "1", "bio": "Two\nlines", "avatar_key": ""}, {"id": "2", "bio": "", "avatar_key": KEPT}]


def test_a_project_picture_that_went_is_left_empty_too(monkeypatch, space):
    """The account took over the picture of an older project row and may delete it; the old row still names it."""
    before = space.rows.read_bytes()
    _storage(monkeypatch, PROJECT)
    object_export.capture_tenant_objects(space.root, space, MODES)
    assert space.projects.read_bytes() == b"id,image_key\r\n3,\r\n" and space.rows.read_bytes() == before


def test_a_complete_export_names_nothing(monkeypatch, space):
    before = space.rows.read_bytes()
    _storage(monkeypatch, None)
    assert len(object_export.capture_tenant_objects(space.root, space, MODES)) == 4
    assert not (space.root / missing_pictures.MEMBER).exists() and space.rows.read_bytes() == before


@pytest.mark.parametrize("absent,error", [(LOGO, storage.BackupObjectMissing), (GONE, storage.BackupStorageError)])
def test_any_other_missing_or_unreadable_file_still_stops_the_export(monkeypatch, space, absent, error):
    _storage(monkeypatch, absent, error)
    monkeypatch.setattr(object_export, "expects_no_file", lambda *_file: False)  # a finished upload
    with pytest.raises(object_export.SourceMigrationObjectError, match=absent):
        object_export.capture_tenant_objects(space.root, space, MODES)
