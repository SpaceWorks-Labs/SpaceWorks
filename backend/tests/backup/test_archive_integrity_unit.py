"""Reading a newer backup back before an older one is deleted (backend-B16-r2 F4), without a database."""
from types import SimpleNamespace

import pytest

from apps.backup import archive_integrity, storage


class _S3Error(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


def _raise(error, cause=None):
    raise error from cause


ANSWERS = {
    "good": lambda: None,
    "damaged": lambda: _raise(storage.BackupVerificationError("digest")),
    "lost": lambda: _raise(storage.BackupStorageError("read"), _S3Error("NoSuchKey")),
    "outage": lambda: _raise(storage.BackupStorageError("read"), _S3Error("SlowDown")),
}


@pytest.fixture
def world(monkeypatch):
    def make(*newest_first):
        rows = [SimpleNamespace(pk=index, object_key=name, size_bytes=1, archive_sha256="a")
                for index, name in enumerate(newest_first)]
        seen = SimpleNamespace(read=[], marked=[])
        monkeypatch.setattr(archive_integrity, "replacements", lambda _archive: rows)
        monkeypatch.setattr(archive_integrity, "mark_damaged", lambda row: seen.marked.append(row.object_key))

        def verify(key, *, expected_size, expected_sha256):
            seen.read.append(key)
            ANSWERS[key]()

        monkeypatch.setattr(storage, "stream_verify", verify)
        return seen
    return make


@pytest.mark.parametrize("newest_first, may_go, read, marked", [
    (["good"], True, ["good"], []),
    (["damaged"], False, ["damaged", "damaged"], ["damaged"]),
    (["lost", "good"], True, ["lost", "lost", "good"], ["lost"]),
    (["outage", "good"], False, ["outage"], []),
    ([], False, [], []),
])
def test_an_old_backup_goes_only_after_a_newer_one_was_read_back(world, newest_first, may_go, read, marked):
    seen, checked = world(*newest_first), {}
    assert archive_integrity.replacement_is_intact(object(), checked) is may_go
    assert (seen.read, seen.marked) == (read, marked)
    # The next old backup of the same run reads nothing again.
    assert archive_integrity.replacement_is_intact(object(), checked) is may_go
    assert (seen.read, seen.marked) == (read, marked)


def test_one_cut_off_download_does_not_condemn_a_backup(world, monkeypatch):
    seen = world("good")
    answers = iter(("damaged", "good"))
    monkeypatch.setattr(storage, "stream_verify", lambda _key, **_expected: ANSWERS[next(answers)]())
    assert archive_integrity.replacement_is_intact(object(), {}) is True
    assert seen.marked == []
