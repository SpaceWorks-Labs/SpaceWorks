"""Exact storage call recipes for private backup capture, offsite copies and restore."""
from hashlib import sha256
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace as NS

from apps.backup import storage
from tests.census.completion_storage_contract_D06 import install

OWNERS = {
    "apps/backup/offsite_client.py": ("stream_copy", "put_index", "read_back", "open_remote", "probe"),
    "apps/backup/storage.py": ("upload_archive", "_download_object", "ensure_versioning_or_quiescence"),
    "apps/backup/storage_promotion.py": ("stream_verify", "create_final_from_staging", "object_exists"),
    "apps/backup/management/commands/fetch_offsite_archive.py": ("Command._list",),
    "apps/backup/object_restore.py": ("_head", "_prepare_rollback", "_upload_replacement",
                                   "rollback_objects", "cleanup_rollback_objects"),
    "apps/backup/object_restore_versions.py": ("delete_versions_newer_than_marker",),
    "apps/backup/managed/staging.py": ("_download",),
}


def prepare(site, fault, monkeypatch, settings, tmp_path):
    module = import_module(site.module)
    sdk, key = fault.sdk, "events/census/image.pdf"
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    monkeypatch.setattr(storage, "client", lambda **kw: sdk)
    expected, code = storage.BackupStorageError, None
    checks = lambda: None
    if site.path.endswith("offsite_client.py"):
        expected = module.OffsiteDestinationError
        fallback = {"stream_copy": "upload_failed", "put_index": "index_upload_failed",
                    "read_back": "read_back_failed", "open_remote": "read_failed", "probe": "probe_write_failed"}[site.owner]
        code = "s3_ServiceUnavailable" if fault.fault == "http_503" else fallback
        if site.owner == "probe":
            # Construct the configured SDK through the real credential reader.
            monkeypatch.setattr(module, "client_for", lambda **kw: sdk)
            destination = NS(prefix="cold", bucket="remote", endpoint_url="https://provider.invalid", region="auto",
                addressing_style="path", get_access_key_id=lambda: "access", get_secret_access_key=lambda: "secret")
            call = lambda: module.probe(destination, nonce="census")
        else:
            call = {
                "stream_copy": lambda: module.stream_copy(BytesIO(b"test"), sdk, "private", key),
                "put_index": lambda: module.put_index(sdk, "private", key, {"size": 4}),
                "read_back": lambda: module.read_back(sdk, "private", key, expected_size=4, expected_sha256=sha256(b"test").hexdigest()),
                "open_remote": lambda: module.open_remote(sdk, "private", key),
            }[site.owner]
    elif site.owner == "upload_archive":
        path = tmp_path / "archive.age"
        path.write_bytes(b"test")
        if site.callee.endswith("put_object"):
            install(tmp_path, settings, sdk)
        call = lambda: module.upload_archive(key, path)
    elif site.owner == "_download_object":
        call = lambda: module.download_object("private", key, tmp_path / "capture", versioned=True)
    elif site.owner == "ensure_versioning_or_quiescence":
        call = lambda: module.ensure_versioning_or_quiescence("private")
    elif site.path.endswith("storage_promotion.py"):
        call = {
            "stream_verify": lambda: module.stream_verify(key, expected_size=4, expected_sha256=sha256(b"test").hexdigest()),
            "create_final_from_staging": lambda: module.create_final_from_staging("staging/" + key, key),
            "object_exists": lambda: module.object_exists(key),
        }[site.owner]
    elif site.owner == "Command._list":
        from django.core.management.base import CommandError
        expected = CommandError
        call = lambda: module.Command()._list(sdk, NS(prefix="cold", bucket="remote"))
    elif site.path.endswith("object_restore.py"):
        call, expected, checks = _restore(module, site, fault, tmp_path)
    elif site.owner == "delete_versions_newer_than_marker":
        expected = type(fault.error)
        sdk.list_object_versions.side_effect = [
            {"Versions": [{"Key": key, "VersionId": "new"}], "IsTruncated": True, "NextKeyMarker": key, "NextVersionIdMarker": "new"},
            {"DeleteMarkers": [{"Key": key, "VersionId": "marker"}]},
        ]
        call = lambda: module.delete_versions_newer_than_marker(sdk, bucket="private", key=key, marker_version_id="marker")
    else:
        # Materialization delegates transport failure to its supervised worker.
        expected = type(fault.error)
        call = lambda: module._download(sdk, NS(object_key=key, size=4, sha256="digest"), None)
    return call, expected, code, checks


def _restore(module, site, fault, tmp_path):
    from apps.backup.models import RestoreRollbackObject
    from tests.backup.test_object_restore import restore_fixture
    sdk, key = fault.sdk, "events/census/image.pdf"
    if site.owner == "_head":
        return lambda: module._head(sdk, "private", key), type(fault.error), lambda: None
    if site.owner == "_upload_replacement":
        path = tmp_path / "replacement"
        path.write_bytes(b"test")
        return (lambda: module._upload_replacement({"bucket_kind": "private", "key": key}, path),
                type(fault.error), lambda: None)
    restore, space = restore_fixture()
    if site.owner == "_prepare_rollback":
        call = lambda: module._prepare_rollback(restore, {"key": key, "bucket_kind": "private",
            "makerspace_id": space.pk}, tmp_path / "journal.jsonl")
        def check():
            assert RestoreRollbackObject.objects.filter(restore=restore).count() == 0
            space.refresh_from_db()
            assert space.storage_bytes_used == 0
        return call, module.ObjectRestoreError, check
    row = RestoreRollbackObject.objects.create(restore=restore, bucket_kind="private", source_key=key,
        source_was_absent=False, copy_key="", expires_at=restore.requested_at)
    if site.owner == "cleanup_rollback_objects":
        row.source_version_id = "v1"
    elif site.callee.endswith("copy_object"):
        row.copy_key = "rollback/" + key
    elif site.ordinal == 2:
        row.source_version_id = "v1"
        fault.overrides["head_object"] = lambda **kw: {"VersionId": "v2"}
    else:
        row.replacement_version_id = "v2"
    row.save()
    before = RestoreRollbackObject.objects.filter(pk=row.pk).values().get()
    def check():
        assert RestoreRollbackObject.objects.filter(pk=row.pk).values().get() == before
    return lambda: getattr(module, site.owner)(restore), type(fault.error), check
