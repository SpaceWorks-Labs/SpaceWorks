"""A backup goes on without a file that is proven gone from the store, and only then (decision 2459)."""
import pytest

from apps.backup import storage
from apps.backup.archive_pictures import capture_space_objects
from apps.backup.build_errors import BackupBuildError
from apps.backup.lost_files import MOSTLY_GONE, files_missing, refuse_if_mostly_gone


def _capture(errors):
    def capture(_root, object_keys, _modes):
        ((kind, files),) = object_keys.items()
        manifest = []
        for key in files:
            if key in errors:
                raise errors[key]
            manifest.append({"bucket_kind": kind, "key": key})
        return manifest
    return capture


def _run(tmp_path, errors, lost, count=2):
    keys = {"private": {f"docs/{number}.pdf": {} for number in range(count)}}
    return capture_space_objects(tmp_path, keys, {}, _capture(errors), lost)


def _gone(*numbers):
    return {f"docs/{number}.pdf": storage.BackupObjectMissing("gone") for number in numbers}


def test_a_proven_absent_file_is_listed_and_the_rest_is_copied(tmp_path):
    lost = []
    manifest, _pictures = _run(tmp_path, _gone(0), lost)
    assert [item["key"] for item in manifest] == ["docs/1.pdf"]
    assert lost == [{"bucket_kind": "private", "key": "docs/0.pdf", "reason": "not in the store"}]
    assert files_missing({"storage": {"not_captured": lost}}) == 1 and files_missing({}) == 0


@pytest.mark.parametrize("error", [storage.BackupStorageError("timed out"), storage.BackupVerificationError("hash")])
def test_any_other_storage_error_still_fails_the_backup(tmp_path, error):
    with pytest.raises(type(error)):
        _run(tmp_path, {"docs/0.pdf": error}, [])


def test_a_backup_fails_when_every_file_is_gone(tmp_path):
    with pytest.raises(BackupBuildError) as refused:
        _run(tmp_path, _gone(0, 1), [])
    assert str(refused.value) == MOSTLY_GONE


@pytest.mark.parametrize("held,lost,fails", [
    (1, 9, False),    # most are gone, but fewer than ten
    (10, 10, False),  # half, not more
    (9, 10, True),    # more than half and at least ten
    (100, 40, False),
])
def test_the_limit_for_a_loss_too_large_to_be_real(held, lost, fails):
    manifest = [{"key": str(number)} for number in range(held)]
    if not fails:
        return refuse_if_mostly_gone(manifest, [None] * lost)
    with pytest.raises(BackupBuildError):
        refuse_if_mostly_gone(manifest, [None] * lost)
