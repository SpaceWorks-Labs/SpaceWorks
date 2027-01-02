"""A file the whole-server backup names without holding it does not stop the extraction of a space (F65)."""
import pytest

from apps.backup.space_extract import ABSENT_LISTS, _absent_of_space, _copy_objects
from apps.backup.space_restore_plan import SpaceRestoreError


@pytest.mark.parametrize("name", ABSENT_LISTS)
def test_a_listed_absent_file_is_accepted(tmp_path, name):
    manifest = {"storage": {"objects": [], name: [{"bucket_kind": "private", "key": "a.jpg"}]}}
    assert _copy_objects(tmp_path, manifest, {"private": {"a.jpg": {}}}, tmp_path / "out") == []


def test_an_unlisted_absent_file_still_stops_the_extraction(tmp_path):
    with pytest.raises(SpaceRestoreError):
        _copy_objects(tmp_path, {"storage": {"objects": []}}, {"private": {"a.jpg": {}}}, tmp_path / "out")


def test_the_new_manifest_keeps_this_spaces_absent_files_and_no_others():
    mine = {"bucket_kind": "private", "key": "a.jpg"}
    other = {"bucket_kind": "private", "key": "other.jpg"}
    manifest = {"storage": {name: [mine, other] for name in ABSENT_LISTS}}
    assert _absent_of_space(manifest, {"private": {"a.jpg": {}}}) == {name: [mine] for name in ABSENT_LISTS}
    assert _absent_of_space(manifest, {"private": {}}) == {}
