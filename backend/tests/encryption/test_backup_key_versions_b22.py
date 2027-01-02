"""backend-B22 r2 F2 and r3 F1 (decisions 2245, 2281): a backup's values are opened before a restore. DB-free."""

import json
import secrets
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.backup import space_restore_keys
from apps.backup.slice_rows import SLICE_ROW_SPECS
from apps.backup.space_restore_plan import KEPT_LIVE, SpaceArchive, SpaceRestoreError, file_name, restorable_labels
from apps.encryption import key_reopen
from apps.encryption.crypto import encrypt
from apps.encryption.key_references import HISTORY_FIELDS, backup_labels, envelopes_in
from apps.encryption.registry import fields_for_label, registered_labels
from apps.events.contributions.models_base import EventBound
from apps.events.judging.models_base import PrivateRecord

REQUEST, HISTORY = "hardware_requests.HardwareRequest", "events.EventAnswerDerivation"
TABLES = {REQUEST: "hardware_requests_hardwarerequest", HISTORY: "events_eventanswerderivation"}
Status = key_reopen.Status
SPACE = SimpleNamespace(pk=5)
RETIRED, ACTIVE, UNOPENABLE, OTHER = (secrets.token_bytes(32) for _ in range(4))


def _archive(tmp_path, tables):
    root = tmp_path / "archive"
    (root / "tenant").mkdir(parents=True)
    (root / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 5}), encoding="utf-8")
    for label, rows in tables.items():
        (root / "tenant" / file_name(label)).write_text(
            json.dumps([{"pk": pk, "fields": fields} for pk, fields in enumerate(rows, 1)]), encoding="utf-8")
    return SpaceArchive(root)


def _sealed(version, dek, *, label=REQUEST, pk=1, field="requester_name", space=5):
    return encrypt(b"Archive Member", dek, key_version=version, makerspace_id=space, table=TABLES[label], pk=pk, field=field)


def _history(version, dek, *, reason_field="reopen_reason_envelope"):
    return {"source_history": [{
        "source_dob_envelope": _sealed(version, dek, label=HISTORY, field="source_dob_envelope"), "version": 1,
        "reason_envelope": _sealed(version, dek, label=HISTORY, field=reason_field)}]}


def test_mapped_values_and_history_name_versions_and_plain_text_does_not():
    three, twelve = _sealed(3, OTHER), _sealed(12, OTHER)
    rows = [{"pk": 1, "fields": {"requester_name": three, "requester_contact_email": "",
                                 "requester_contact_phone": None, "remarks": "pii:gcm:v1:8:n:c"}},
            {"pk": 2, "fields": {"requester_name": "typed pii:gcm:v1:9:n:c", "requester_contact_email": twelve}}]
    assert [item[:3] for item in envelopes_in(REQUEST, rows)] == [
        (3, 1, "requester_name"), (12, 2, "requester_contact_email")]
    history = [{"pk": 1, "fields": {"source_history": [
        {"source_dob_envelope": "pii:gcm:v1:1:n:c", "reason_envelope": "pii:gcm:v1:2:n:c", "version": 7}]}}]
    assert [item[:3] for item in envelopes_in(HISTORY, history)] == [
        (1, 1, "source_dob_envelope"), (2, 1, "reopen_reason_envelope")]
    assert list(envelopes_in(HISTORY, [{"pk": 1, "fields": {}}])) == []


def test_every_type_that_can_name_a_key_is_read_from_the_backup():
    assert set(backup_labels()) == {*registered_labels(), *(label for label, _name, _path in HISTORY_FIELDS)}


@pytest.fixture
def keys(monkeypatch, settings):
    """Key rows of the space: version 1 retired, 2 in use, 3 with a wrapping nobody can open."""
    settings.PII_ENCRYPTION_ENABLED = True
    saved, audited, unwrapped, asked, locked = [], [], [], [], []

    def row(version, status, dek):
        item = SimpleNamespace(version=version, status=status, disabled_at="then", makerspace_id=5,
                               broker_backend="local", wrapped_dek=dek)
        item.save = lambda update_fields: saved.append((version, item.status, item.disabled_at, tuple(update_fields)))
        return item

    rows = [row(1, Status.DISABLED, RETIRED), row(2, Status.ACTIVE, ACTIVE), row(3, Status.ROTATED, UNOPENABLE)]

    class _Query(list):
        def select_for_update(self):
            locked.append(len(asked))
            return self

        def order_by(self, _name):
            return self

        def filter(self, *, makerspace_id, version__in=(1, 2, 3)):
            asked.append(sorted(version__in))
            return _Query(item for item in self if item.version in version__in)

    def unwrap(wrapped, _space, version):
        unwrapped.append(version)
        if wrapped == UNOPENABLE:
            raise RuntimeError("secret detail")
        return wrapped

    monkeypatch.setattr(key_reopen, "MakerspaceEncryptionKey", SimpleNamespace(objects=_Query(rows)))
    monkeypatch.setattr(key_reopen, "broker_for_backend", lambda _backend: SimpleNamespace(unwrap_dek=unwrap))
    monkeypatch.setattr(key_reopen, "_audit", lambda action, _space, versions: audited.append((action, versions)))
    # Which rows of a kept type come back is asked of the database; these archives hold none.
    monkeypatch.setattr(space_restore_keys, "returning_rows", lambda model, archive: archive.rows(model._meta.label))
    return SimpleNamespace(saved=saved, audited=audited, unwrapped=unwrapped, asked=asked, locked=locked)


def _refusal(archive, keys):
    with pytest.raises(SpaceRestoreError) as refused:
        space_restore_keys.reopen_archive_keys(SPACE, archive)
    assert keys.saved == [] and keys.audited == []
    assert "Archive Member" not in str(refused.value) and "secret detail" not in str(refused.value)
    return refused.value


def test_a_restore_reopens_only_the_retired_version_the_backup_names(tmp_path, keys):
    archive = _archive(tmp_path, {REQUEST: [{"requester_name": _sealed(1, RETIRED)}], HISTORY: [_history(2, ACTIVE)]})
    assert space_restore_keys.reopen_archive_keys(SPACE, archive) == [1]
    assert keys.saved == [(1, Status.ROTATED, None, ("status", "disabled_at"))]
    assert keys.audited == [("encryption.dek_reopened", [1])]
    assert space_restore_keys.reopen_archive_keys(SPACE, archive) == [] and len(keys.audited) == 1


def test_every_version_the_backup_names_is_locked_also_one_that_looks_usable(tmp_path, keys):
    """B22-r4 F1: a key retired after the restore's snapshot still reads as rotated there."""
    archive = _archive(tmp_path, {REQUEST: [{"requester_name": _sealed(1, RETIRED)}], HISTORY: [_history(2, ACTIVE)]})
    space_restore_keys.reopen_archive_keys(SPACE, archive)
    assert keys.asked[keys.locked[0]] == [1, 2]
    assert [saved[0] for saved in keys.saved] == [1]


def test_a_key_that_does_not_unwrap_asks_for_the_earlier_master_key(tmp_path, keys):
    archive = _archive(tmp_path, {REQUEST: [{"requester_name": _sealed(3, UNOPENABLE),
                                            "requester_contact_email": _sealed(1, RETIRED, field="requester_contact_email")}]})
    refused = _refusal(archive, keys)
    assert refused.code == "archive_key_unavailable"
    assert "version 3 " in str(refused) and "PII_MASTER_KEY_PREVIOUS" in str(refused)


@pytest.mark.parametrize(("version", "tables"), [
    (2, {REQUEST: [{"requester_name": _sealed(2, OTHER)}]}),  # the number is here, the key is another one
    (4, {REQUEST: [{"requester_name": _sealed(4, OTHER)}]}),  # no key row at all
    (2, {HISTORY: [_history(2, OTHER)]}),  # only a history entry names it
    (2, {HISTORY: [_history(2, ACTIVE, reason_field="reason_envelope")]}),  # sealed for another column
    (2, {REQUEST: [{"requester_name": _sealed(2, ACTIVE, space=6)}]}),  # sealed for another space
])
def test_a_missing_or_different_key_is_refused_in_its_own_words(tmp_path, keys, version, tables):
    refused = _refusal(_archive(tmp_path, tables), keys)
    assert refused.code == "archive_key_mismatch"
    assert f"version {version} " in str(refused) and "PII_MASTER_KEY_PREVIOUS" not in str(refused)


def test_every_value_is_opened_and_each_key_is_unwrapped_once(tmp_path, keys):
    """One number can cover values of two keys: the last of 300 rows is the only wrong one."""
    rows = [{"requester_name": _sealed(2, ACTIVE, pk=pk)} for pk in range(1, 300)]
    good = _archive(tmp_path / "good", {REQUEST: rows})
    assert space_restore_keys.required_versions(SPACE, good) == {2} and keys.unwrapped == [2]
    mixed = _archive(tmp_path / "mixed", {REQUEST: [*rows, {"requester_name": _sealed(2, OTHER, pk=300)}]})
    assert _refusal(mixed, keys).code == "archive_key_mismatch"


def test_a_row_the_restore_leaves_alone_is_not_checked(tmp_path, keys, monkeypatch):
    archive = _archive(tmp_path, {REQUEST: [{"requester_name": _sealed(2, OTHER)}]})
    monkeypatch.setattr(space_restore_keys, "returning_rows", lambda model, archive: [])
    assert space_restore_keys.required_versions(SPACE, archive) == set()


def test_every_sealed_type_in_a_backup_is_checked_and_belongs_to_the_space_it_was_sealed_for():
    checked = {*restorable_labels(), *KEPT_LIVE}
    archived = set(backup_labels()) & set(SLICE_ROW_SPECS)
    assert {REQUEST, HISTORY} <= archived <= checked
    for label in archived:
        owners = SLICE_ROW_SPECS[label][1].any_paths
        for item in fields_for_label(label):
            path = item.makerspace_path.replace(".", "__").removesuffix("_id")
            if issubclass(apps.get_model(label), (EventBound, PrivateRecord)):
                path = "event__makerspace"  # their own space column is always written from the event's
            # an attendance attestation names its claim's event both ways
            assert {path, path.removeprefix("claim__")} & set(owners), label
