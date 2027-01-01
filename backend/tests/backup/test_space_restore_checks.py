"""Damaged files, and station devices, are told before the restore; no row is committed for a lost file."""
import pytest

from apps.backup.space_restore_checks import damaged_files, stations_to_set_up
from apps.backup.space_restore_plan import SpaceRestoreError
from apps.backup.space_restore_preview import compute_preview
from apps.makerspaces.models import Makerspace
from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
from tests.backup.test_person_projection import _restore
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_damaged_file_blocks_the_preview_and_apply_writes_no_row(tmp_path):
    with enabled_encryption():
        space, _request = seed_space("files-space", make_user("files-member"))
        archive = build_space_archive(space, tmp_path / "archive")
        assert damaged_files(archive) == {"count": 0, "names": []} and stations_to_set_up(space) == 0
        (item,) = archive.objects()
        archive.object_path(item).write_bytes(b"not the file")
        Makerspace.objects.filter(pk=space.pk).update(name="Changed since")

        preview = compute_preview(space, archive)
        assert preview["blocked"] and preview["damaged_files"] == {"count": 1, "names": [item["key"]]}
        with pytest.raises(SpaceRestoreError) as refused:
            _restore(space, archive)
        assert refused.value.code == "archive_files_damaged"
        assert Makerspace.objects.get(pk=space.pk).name == "Changed since"
        archive.object_path(item).unlink()
        assert damaged_files(archive)["count"] == 1
