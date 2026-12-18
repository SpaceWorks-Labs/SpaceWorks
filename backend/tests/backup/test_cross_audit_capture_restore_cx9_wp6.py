"""Archive input cannot escape its root or accept altered/ambiguous payload ledgers."""
import hashlib

import pytest

from apps.backup import storage
from apps.backup.digests import ArchiveDigestError, verify_content_ledger

pytestmark = pytest.mark.area_backup


@pytest.mark.parametrize("relative", ["../outside.dump", "/outside.dump", "a/../../outside.dump", ""])
def test_content_ledger_refuses_path_escape_with_exact_error_and_no_file_changes(tmp_path, relative):
    payload = tmp_path / "database.dump"
    payload.write_bytes(b"private-database")
    entry = {"path": relative, "size": 16, "sha256": hashlib.sha256(payload.read_bytes()).hexdigest()}
    with pytest.raises(ArchiveDigestError) as error:
        verify_content_ledger(tmp_path, [entry], require_ledger=True)
    assert str(error.value) == f"Archive content verification failed for {relative or '<missing path>'}."
    assert [(p.name, p.read_bytes()) for p in tmp_path.iterdir()] == [("database.dump", b"private-database")]


@pytest.mark.parametrize("invalid", ["size_small", "size_large", "size_boolean", "digest", "missing", "duplicate"])
def test_archive_payload_integrity_refusal_never_changes_the_original_bytes(tmp_path, invalid):
    payload = tmp_path / "database.dump"
    data = "حساب 🔧".encode()
    payload.write_bytes(data)
    entry = {"path": "database.dump", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    assert verify_content_ledger(tmp_path, [entry], require_ledger=True) is None
    if invalid == "size_small":
        entry["size"] -= 1
    elif invalid == "size_large":
        entry["size"] += 1
    elif invalid == "size_boolean":
        entry["size"] = True
    elif invalid == "digest":
        entry["sha256"] = "0" * 64
    elif invalid == "missing":
        entry["path"] = "missing.dump"
    entries = [entry, dict(entry)] if invalid == "duplicate" else [entry]
    with pytest.raises(ArchiveDigestError) as error:
        verify_content_ledger(tmp_path, entries, require_ledger=True)
    assert str(error.value) == ("Archive content ledger contains duplicate path database.dump."
        if invalid == "duplicate" else f"Archive content verification failed for {entry['path']}.")
    assert payload.read_bytes() == data


@pytest.mark.parametrize("versioned", [False, True])
def test_staged_capture_restores_final_key_without_changing_source_bytes(tmp_path, monkeypatch, settings, versioned):
    final_key = "evidence/7/private.jpg"
    data, calls = b"private staged issue evidence", []
    destination = tmp_path / "private.jpg"

    def read(bucket, key, path, *, versioned):
        calls.append((bucket, key, versioned))
        if key == final_key:
            raise storage.BackupObjectMissing("not promoted yet")
        assert key == "staging/" + final_key
        path.write_bytes(data)
        return {"key": key, "version_id": "staged-version" if versioned else None,
                "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    monkeypatch.setattr(storage, "_download_object", read)
    captured = storage.download_object(settings.AWS_STORAGE_BUCKET_NAME, final_key,
        destination, versioned=versioned)
    assert calls == [(settings.AWS_STORAGE_BUCKET_NAME, final_key, versioned),
                     (settings.AWS_STORAGE_BUCKET_NAME, "staging/" + final_key, versioned)]
    assert captured == {"key": final_key, "version_id": "staged-version" if versioned else None,
        "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    assert destination.read_bytes() == data
