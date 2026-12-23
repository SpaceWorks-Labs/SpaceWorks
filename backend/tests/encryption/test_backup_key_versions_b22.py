"""backend-B22-r2 F2 (decision 2245): one rule says which key versions a one-space backup needs."""

import json
from types import SimpleNamespace

import pytest

from apps.backup import space_restore_keys
from apps.backup.space_restore_plan import SpaceRestoreError, file_name, SpaceArchive
from apps.encryption import key_reopen
from apps.encryption.key_references import HISTORY_FIELDS, backup_labels, versions_named_in
from apps.encryption.registry import registered_labels

REQUEST, HISTORY = "hardware_requests.HardwareRequest", "events.EventAnswerDerivation"
Status = key_reopen.Status


def _archive(tmp_path, tables):
    root = tmp_path / "archive"
    (root / "tenant").mkdir(parents=True)
    (root / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 5}), encoding="utf-8")
    for label, fields in tables.items():
        (root / "tenant" / file_name(label)).write_text(
            json.dumps([{"pk": 1, "fields": fields}]), encoding="utf-8")
    return SpaceArchive(root)


def test_mapped_values_and_history_name_versions_and_plain_text_does_not():
    rows = [{"pk": 1, "fields": {"requester_name": "pii:gcm:v1:3:n:c", "requester_contact_email": "",
                                 "requester_contact_phone": None, "remarks": "pii:gcm:v1:8:n:c"}},
            {"pk": 2, "fields": {"requester_name": "typed pii:gcm:v1:9:n:c", "requester_contact_email": "pii:gcm:v1:12:n:c"}}]
    assert versions_named_in(REQUEST, rows) == {3, 12}
    history = [{"pk": 1, "fields": {"source_history": [{"value": "pii:gcm:v1:1:n:c"}, {"value": "pii:gcm:v1:2:n:c"}]}}]
    assert versions_named_in(HISTORY, history) == {1, 2}
    assert versions_named_in(HISTORY, [{"pk": 1, "fields": {}}]) == set()


def test_every_type_that_can_name_a_key_is_read_from_the_backup():
    assert set(backup_labels()) == {*registered_labels(), *(label for label, _name, _path in HISTORY_FIELDS)}


@pytest.fixture
def keys(monkeypatch):
    """Key rows of the space: version 1 retired, 2 in use, 3 with a wrapping nobody can open."""
    saved, audited = [], []

    def row(version, status):
        item = SimpleNamespace(version=version, status=status, disabled_at="then", makerspace_id=5,
                               broker_backend="local", wrapped_dek=version)
        item.save = lambda update_fields: saved.append((version, item.status, item.disabled_at, tuple(update_fields)))
        return item

    rows = [row(1, Status.DISABLED), row(2, Status.ACTIVE), row(3, Status.ROTATED)]

    class _Query(list):
        def select_for_update(self):
            return self

        def order_by(self, _name):
            return self

        def filter(self, *, makerspace_id, version__in, status=None):
            return _Query(item for item in self if item.version in version__in and status in (None, item.status))

    def unwrap(wrapped, _space, _version):
        if wrapped == 3:
            raise RuntimeError("secret detail")
        return b"k" * 32

    monkeypatch.setattr(key_reopen, "MakerspaceEncryptionKey", SimpleNamespace(objects=_Query(rows)))
    monkeypatch.setattr(key_reopen, "broker_for_backend", lambda _backend: SimpleNamespace(unwrap_dek=unwrap))
    monkeypatch.setattr(key_reopen, "_audit", lambda action, _space, versions: audited.append((action, versions)))
    return SimpleNamespace(saved=saved, audited=audited)


def test_a_restore_reopens_only_the_retired_version_the_backup_names(tmp_path, keys):
    archive = _archive(tmp_path, {REQUEST: {"requester_name": "pii:gcm:v1:1:n:c"}, HISTORY: {"source_history": ["pii:gcm:v1:2:n:c"]}})
    space = SimpleNamespace(pk=5)
    assert space_restore_keys.reopen_archive_keys(space, archive) == [1]
    assert keys.saved == [(1, Status.ROTATED, None, ("status", "disabled_at"))]
    assert keys.audited == [("encryption.dek_reopened", [1])]
    assert space_restore_keys.reopen_archive_keys(space, archive) == [] and len(keys.audited) == 1


@pytest.mark.parametrize("version", [3, 4])  # a wrapping nobody can open, and no key row at all
def test_a_backup_whose_key_is_gone_is_refused_and_nothing_changes(tmp_path, keys, version):
    archive = _archive(tmp_path, {REQUEST: {"requester_name": f"pii:gcm:v1:{version}:n:c",
                                            "requester_contact_email": "pii:gcm:v1:1:n:c"}})
    with pytest.raises(SpaceRestoreError) as refused:
        space_restore_keys.reopen_archive_keys(SimpleNamespace(pk=5), archive)
    assert refused.value.code == "archive_key_unavailable"
    assert f"version {version} " in str(refused.value) and "secret detail" not in str(refused.value)
    assert keys.saved == [] and keys.audited == []
