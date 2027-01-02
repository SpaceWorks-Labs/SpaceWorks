"""Decision 2402: no upload the disk cannot take, and no assembly inside a request."""
from collections import namedtuple
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.tenant_migration import cloud_import_upload, import_disk, services_import_upload

Usage = namedtuple("Usage", "total used free")


def _free(monkeypatch, free):
    monkeypatch.setattr(import_disk.shutil, "disk_usage", lambda path: Usage(free, 0, free))


def test_room_is_required_for_what_is_left_and_a_reserve(monkeypatch):
    _free(monkeypatch, import_disk.RESERVE_BYTES + 10)
    import_disk.require_room(".", 10)
    with pytest.raises(import_disk.ImportDiskFullError, match="free disk space"):
        import_disk.require_room(".", 11)


def test_the_first_part_is_refused_before_a_file_is_made(monkeypatch, settings, tmp_path):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "self_hosted"
    settings.BACKUP_OPS_DIR = str(tmp_path)
    monkeypatch.setattr(services_import_upload, "_require_superadmin", lambda actor: None)
    _free(monkeypatch, import_disk.RESERVE_BYTES)
    with pytest.raises(import_disk.ImportDiskFullError):
        services_import_upload.start_import_upload(actor=None, source_archive_digest="0" * 64, archive_bytes=5)
    assert not list((tmp_path / "tenant-imports").iterdir())


def test_completing_a_managed_upload_does_not_assemble_in_the_request(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    monkeypatch.setattr(services_import_upload, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(services_import_upload.transaction, "atomic", nullcontext)
    monkeypatch.setattr(cloud_import_upload, "assemble", lambda job: pytest.fail("assembled in the request"))
    monkeypatch.setattr(services_import_upload, "_complete_locked",
                        lambda actor, job_id: SimpleNamespace(pk=job_id))
    assert services_import_upload.complete_import_upload(actor=None, job_id=7).pk == 7
