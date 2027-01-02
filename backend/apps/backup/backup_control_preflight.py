"""Preflight for the deployment restore path driven by scripts/restore.sh."""

import hmac
import os
from pathlib import Path
import re
import shutil

from django.conf import settings
from django.core.management.base import CommandError
from django.db import connections
from apps.backup import storage
from apps.backup.digests import ArchiveDigestError, sha256_file, verify_content_ledger
from apps.backup.import_preflight import (
    ImportPreflightError, _validate_continuity_secrets, _validate_format, _validate_signature,
)
from apps.backup.import_preflight_bundle import (
    read_bundle_manifest,
    read_json_file,
    validate_bundle,
)
from apps.backup.models import BackupArchive, RestoreOperation
from apps.backup.release_match import refusal
from apps.backup.restore_services import set_stage


def run_restore_preflight(
    restore_id,
    manifest_path,
    *,
    current_oci_digest,
    bundle_path,
    encrypted_file,
    decrypted_bundle,
    continuity_secrets,
    build_info,
    check_setting_policies,
):
    restore = RestoreOperation.objects.select_related("archive").get(pk=restore_id)
    archive = restore.archive
    if (
        archive.status != BackupArchive.Status.AVAILABLE
        or archive.expires_at is None
        or not archive.age_encrypted
    ):
        raise CommandError(
            "The selected archive is not a completed age-encrypted deployment backup."
        )
    if not manifest_path and not decrypted_bundle:
        raise CommandError("Restore preflight requires the decrypted archive.")
    try:
        manifest = (read_json_file(manifest_path, "manifest") if manifest_path
                    else read_bundle_manifest(decrypted_bundle))
        if isinstance(manifest, dict) and manifest.get("partial") is True:
            raise CommandError(
                "This archive excludes makerspaces from its readable main and cannot be restored."
            )
        _validate_format(manifest)
        _validate_signature(manifest)
        if manifest != archive.manifest or manifest["archive_id"] != str(archive.pk):
            raise CommandError("The authenticated archive manifest does not match the restore intent.")
        if not encrypted_file or not decrypted_bundle or not re.fullmatch(r"[0-9a-f]{64}", archive.archive_sha256):
            raise CommandError("Restore preflight requires the archive files and a registered SHA-256.")
        if not hmac.compare_digest(sha256_file(encrypted_file), archive.archive_sha256):
            raise CommandError("The archive ciphertext differs from the registered SHA-256.")
        if read_bundle_manifest(decrypted_bundle) != manifest:
            raise CommandError("The decrypted manifest differs from the registered manifest.")
        facts, contents, continuity = validate_bundle(decrypted_bundle, manifest, manifest_path, continuity_secrets)
        if facts is None:
            _validate_continuity_secrets(continuity)
            _check_legacy_continuity(continuity)
        if bundle_path:
            if read_json_file(Path(bundle_path, "manifest.json"), "manifest") != manifest:
                raise CommandError("The extracted manifest differs from the registered manifest.")
            verify_content_ledger(bundle_path, contents, require_ledger=True)
    except (ImportPreflightError, ArchiveDigestError) as exc:
        raise CommandError(str(exc)) from exc
    except (OSError, TypeError) as exc:
        raise CommandError("The restore input is unreadable.") from exc
    _validate_host(
        manifest, facts["settings"] if facts is not None else None,
        current_oci_digest=current_oci_digest,
        build_info=build_info,
        check_setting_policies=check_setting_policies,
    )
    if restore.stage == RestoreOperation.Stage.CLAIMED:
        set_stage(restore_id, RestoreOperation.Stage.PREFLIGHT)
    return "preflight-ok"


def _check_legacy_continuity(continuity):
    mismatched = []
    for name, value in continuity.items():
        current = settings.EVENT_STATION_PIN_PEPPER if name == "EVENT_STATION_PIN_PEPPER" else os.environ.get(name, "")
        if not hmac.compare_digest(current.encode("utf-8"), value.encode("utf-8")):
            mismatched.append(name)
    if mismatched:
        raise ImportPreflightError("continuity_secret_mismatch", f"host continuity differs for {', '.join(sorted(mismatched))}.")


def _validate_host(
    manifest, archived_settings, *, current_oci_digest, build_info,
    check_setting_policies,
):
    source_major = manifest.get("postgres", {}).get("source_server_major")
    with connections["default"].cursor() as cursor:
        cursor.execute("SHOW server_version_num")
        target_major = int(cursor.fetchone()[0]) // 10000
    if (
        type(source_major) is not int
        or source_major not in {14, 15, 16, 17}
        or target_major < source_major
    ):
        raise CommandError(
            f"Unsupported PostgreSQL restore: source={source_major}, target={target_major}."
        )
    ops = Path(settings.BACKUP_OPS_DIR)
    if not ops.is_dir() or not os.access(ops, os.R_OK | os.W_OK | os.X_OK):
        raise CommandError(
            "The shared host operation mount is unavailable; legacy in-place restore is excluded."
        )
    for command in ("age", "pg_restore", "pg_dump"):
        if shutil.which(command) is None:
            raise CommandError(f"Required restore binary is missing: {command}.")
    archived_build = manifest.get("build", {})
    current_build = build_info()
    if archived_build.get("source_hash") != current_build.get("source_hash"):
        raise CommandError(f"Archive and running image build identities do not match. {refusal(manifest)}")
    archived_oci = manifest.get("oci_digest") or ""
    current_oci = current_oci_digest or os.environ.get("SPACEWORKS_OCI_DIGEST", "")
    if archived_oci and current_oci and archived_oci != current_oci:
        raise CommandError(f"Archive and running OCI digests do not match. {refusal(manifest)}")
    if archived_settings is not None:
        check_setting_policies(archived_settings)
    for bucket in (settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET):
        try:
            storage.client().head_bucket(Bucket=bucket)
        except Exception as exc:
            raise CommandError(
                f"Object-storage capability probe failed for bucket {bucket}."
            ) from exc
