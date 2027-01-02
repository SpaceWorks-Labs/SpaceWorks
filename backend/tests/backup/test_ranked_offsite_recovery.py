"""Recover a deployment's row, object and encryption key from one verified offsite copy."""

import json
import shutil
import subprocess
import tarfile
from contextlib import closing
from pathlib import PurePosixPath
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.test import override_settings
from django.utils.dateparse import parse_datetime

from apps.backup import storage
from apps.backup.import_preflight import validate_import_preflight, verified_restore_objects
from apps.backup.models import BackupArchive, BackupDestinationUpload
from apps.backup.object_restore import _upload_replacement
from apps.backup.offsite_push import enqueue_offsite_uploads, push_due_uploads
from apps.backup.projection_databases import restore_dump, temporary_database
from apps.backup.services import create_archive, run_archive
from apps.encryption.brokers.local import LocalMasterKeyBroker
from apps.encryption.crypto import decrypt, parse_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import Makerspace
from tests.backup.offsite_test_support import destination_bucket, make_destination, offsite_bucket  # noqa: F401
from tests.backup.space_restore_helpers import make_user, put_public
from tests.backup.test_compound_archive_e3 import allow_projection_databases  # noqa: F401
from tests.backup.test_space_restore_flow import _keypair, _superadmin
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _copy_members(bundle, root, names):
    with tarfile.open(bundle) as archive:
        members = {PurePosixPath(member.name).as_posix(): member for member in archive}
        for name in names:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(members[name]) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)


def test_an_offsite_deployment_copy_recovers_the_row_its_object_and_its_key(
    allow_projection_databases, monkeypatch, offsite_bucket, settings, tmp_path,
):
    if not all(shutil.which(binary) for binary in ("age", "age-keygen")):
        pytest.skip("the offsite deployment recovery check needs age and age-keygen")

    identity, recipient = _keypair(tmp_path, "offline-operator")
    settings.BACKUP_AGE_RECIPIENT = recipient
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = 0
    monkeypatch.setenv("SPACEWORKS_OCI_DIGEST", "sha256:" + "a" * 64)
    monkeypatch.setenv("SECRET_KEY", settings.SECRET_KEY)
    logo = b"ranked recovery fixture"
    email = "archived-borrower@example.test"

    with enabled_encryption(dual_read=False):
        monkeypatch.setenv("PII_MASTER_KEY", settings.PII_MASTER_KEY)
        monkeypatch.setenv("PII_SEARCH_HASH_KEY", settings.PII_SEARCH_HASH_KEY)
        space = Makerspace.objects.create(name="Offsite recovery", slug=f"offsite-{uuid4().hex[:12]}")
        space.logo_key = f"backup-recovery/{space.slug}/logo.png"
        put_public(space.logo_key, logo)
        space.save(update_fields=["logo_key"])
        borrower = make_user("offsite-borrower")
        request = HardwareRequest.objects.create(
            makerspace=space, requester=borrower, requester_username=borrower.username,
            requester_name="Archived borrower", requester_contact_email=email,
        )
        archive = run_archive(create_archive(_superadmin(), scope=BackupArchive.Scope.DEPLOYMENT).pk)

    assert archive.status == BackupArchive.Status.AVAILABLE, archive.failure_detail
    assert archive.manifest["snapshot_at"] == archive.manifest["source_timestamp"]
    assert parse_datetime(archive.manifest["snapshot_at"]) <= archive.completed_at

    destination = make_destination(offsite_bucket)
    assert enqueue_offsite_uploads() == 1
    assert push_due_uploads() == 1
    upload = BackupDestinationUpload.objects.get(destination=destination, archive_id_snapshot=archive.pk)
    assert (upload.state, upload.verified_sha256) == (BackupDestinationUpload.State.BYTES_VERIFIED,
                                                     archive.archive_sha256)
    assert storage.delete_archive(archive.object_key) is True
    assert storage.object_exists(archive.object_key) is False

    credentials = tmp_path / "destination.json"
    credentials.write_text(json.dumps({
        "endpoint_url": destination.endpoint_url, "bucket": destination.bucket,
        "region": destination.region, "prefix": destination.prefix,
        "addressing_style": destination.addressing_style,
        "access_key_id": settings.AWS_ACCESS_KEY_ID,
        "secret_access_key": settings.AWS_SECRET_ACCESS_KEY,
    }), encoding="utf-8")
    credentials.chmod(0o600)
    encrypted = tmp_path / "recovery.tar.age"
    call_command("fetch_offsite_archive", credentials_file=str(credentials), archive_id=str(archive.pk),
                 output=str(encrypted), expected_sha256=archive.archive_sha256)
    bundle = tmp_path / "recovery.tar"
    subprocess.run(["age", "--decrypt", "-i", str(identity), "-o", str(bundle), str(encrypted)],
                   check=True, capture_output=True)

    root = tmp_path / "extracted"
    _copy_members(bundle, root, ("manifest.json", "keys/env.json"))
    manifest_file, key_file = root / "manifest.json", root / "keys/env.json"
    preflight = validate_import_preflight(
        encrypted_file=encrypted, bundle=bundle, manifest_file=manifest_file,
        continuity_secrets_file=key_file, expected_sha256=archive.archive_sha256,
    )
    assert preflight.manifest == archive.manifest
    _copy_members(bundle, root, ("database.dump", "restore-facts.json"))
    facts = verified_restore_objects(preflight.manifest, root)
    assert [(item["bucket_kind"], item["key"]) for item in facts] == [("public_image", space.logo_key)]
    object_member = f"objects/public_image/{space.logo_key}"
    _copy_members(bundle, root, (object_member,))
    recovered_master_key = json.loads(key_file.read_text(encoding="utf-8"))["PII_MASTER_KEY"]

    with temporary_database("ranked_recovery") as (alias, database_name):
        restore_dump(root / "database.dump", database_name)
        restored_space = Makerspace.objects.using(alias).get(pk=space.pk)
        restored_request = HardwareRequest.objects.using(alias).filter(pk=request.pk)
        restored_space_id, requester_id, ciphertext = restored_request.values_list(
            "makerspace_id", "requester_id", "requester_contact_email",
        ).get()
        assert (restored_space_id, requester_id, restored_space.logo_key) == (space.pk, borrower.pk, space.logo_key)
        version, _, _ = parse_envelope(ciphertext)
        wrapped = MakerspaceEncryptionKey.objects.using(alias).get(makerspace_id=restored_space_id, version=version)
        broker = LocalMasterKeyBroker(master_key=recovered_master_key)
        dek = broker.unwrap_dek(wrapped.wrapped_dek, restored_space_id, version)
        assert decrypt(ciphertext, dek, makerspace_id=restored_space_id,
                       table=HardwareRequest._meta.db_table, pk=request.pk,
                       field="requester_contact_email") == email.encode()

        recovery_bucket = destination_bucket()
        with override_settings(PUBLIC_IMAGE_BUCKET=recovery_bucket):
            _upload_replacement(facts[0], root / object_member)
            restored_object = storage.client().get_object(Bucket=recovery_bucket, Key=restored_space.logo_key)
            with closing(restored_object["Body"]) as body:
                assert body.read() == logo
