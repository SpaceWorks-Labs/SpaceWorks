"""backend-B22 r2 F2, r3 F1: a one-space backup restores after its key was retired, never under another key.

Needs PostgreSQL 16.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import OperationalError, connection, transaction

from apps.audit.models import AuditLog
from apps.backup.space_restore_apply import apply_space_restore
from apps.backup.space_restore_plan import SpaceRestoreError
from apps.backup.space_restore_preview import compute_preview
from apps.core.lock_order import lock_makerspace
from apps.encryption.cache import dek_cache
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.readiness import assert_ready
from apps.encryption.rotation import start_dek_rotation
from apps.encryption.services import broker_for_backend, disable_dek
from apps.hardware_requests.models import HardwareRequest
from tests.backup.space_restore_helpers import build_space_archive, fingerprint, make_user, seed_space
from tests.encryption.conftest import enabled_encryption
from tests.encryption.test_key_rotation import _run_to_completion, _superadmin

pytestmark = pytest.mark.django_db(transaction=True)


def _archived_then_rotated(tmp_path, slug):
    space, request = seed_space(slug, make_user(f"{slug}-member"))
    archive = build_space_archive(space, tmp_path / "archive")
    start_dek_rotation(_superadmin(), space)
    _run_to_completion()
    dek_cache.clear()
    assert _key(space).status == "disabled"
    return space, request, archive


def _key(space):
    return MakerspaceEncryptionKey.objects.get(makerspace=space, version=1)


def _apply(space, archive):
    with transaction.atomic():
        return apply_space_restore(lock_makerspace(space.pk, role="lock_only"), archive)


def test_the_restored_values_read_back_and_the_next_rotation_retires_the_key_again(tmp_path):
    with enabled_encryption():
        space, request, archive = _archived_then_rotated(tmp_path, "retired-key")
        compute_preview(space, archive)
        assert _key(space).status == "disabled"  # the preview changes nothing
        _apply(space, archive)
        assert HardwareRequest.objects.get(pk=request.pk).requester_name == "Archive Member"
        assert _key(space).status == "rotated"
        entry = AuditLog.objects.get(makerspace=space, action="encryption.dek_reopened")
        assert entry.meta == {"makerspace_id": space.pk, "versions": [1]}
        assert_ready()
        start_dek_rotation(_superadmin(), space)
        _run_to_completion()
        assert _key(space).status == "disabled"


def test_a_key_nobody_can_open_refuses_the_preview_and_the_restore(tmp_path):
    with enabled_encryption():
        space, request, archive = _archived_then_rotated(tmp_path, "lost-key")
        with connection.cursor() as cursor:
            cursor.execute("UPDATE encryption_makerspaceencryptionkey SET wrapped_dek = %s WHERE id = %s",
                           [b"unreadable", _key(space).pk])
        HardwareRequest.objects.filter(pk=request.pk).update(status="rejected")
        for step in (compute_preview, _apply):
            with pytest.raises(SpaceRestoreError) as refused:
                step(space, archive)
            assert refused.value.code == "archive_key_unavailable"
        assert HardwareRequest.objects.get(pk=request.pk).status == "rejected"
        assert _key(space).status == "disabled"
        assert not AuditLog.objects.filter(makerspace=space, action="encryption.dek_reopened").exists()


def _replace_key(row):
    """What an older full restore followed by a rotation leaves: the same number, a new random key."""
    broker = broker_for_backend(row.broker_backend)
    with connection.cursor() as cursor:
        cursor.execute("UPDATE encryption_makerspaceencryptionkey SET wrapped_dek = %s WHERE id = %s",
                       [broker.create_dek(row.makerspace_id, row.version).wrapped_dek, row.pk])
    dek_cache.clear()


def test_another_key_under_the_same_number_refuses_the_preview_and_the_restore(tmp_path):
    with enabled_encryption():
        space, _request, _old = _archived_then_rotated(tmp_path, "other-key")
        archive = build_space_archive(space, tmp_path / "second")
        _replace_key(MakerspaceEncryptionKey.objects.get(makerspace=space, version=2))
        before = fingerprint(space.pk)
        entries = AuditLog.objects.count()
        for step in (compute_preview, _apply):
            with pytest.raises(SpaceRestoreError) as refused:
                step(space, archive)
            assert refused.value.code == "archive_key_mismatch"
        assert fingerprint(space.pk) == before and AuditLog.objects.count() == entries
        assert _key(space).status == "disabled"


def test_a_key_retired_after_the_restore_took_its_snapshot_refuses_the_restore(tmp_path):
    """B22-r4 F1: two connections; the retirement commits between the snapshot and the key locks."""
    with enabled_encryption():
        space, _request, archive = _archived_then_rotated(tmp_path, "raced-key")
        # Version 1 is kept by nothing any more, but still counts as usable when the restore starts.
        MakerspaceEncryptionKey.objects.filter(makerspace=space, version=1).update(status="rotated", disabled_at=None)
        before = fingerprint(space.pk)

        def retire():
            try:
                disable_dek(space.pk, 1)
                return fingerprint(space.pk)
            finally:
                connection.close()

        with pytest.raises(OperationalError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                assert _key(space).status == "rotated"  # the snapshot is taken here
                with ThreadPoolExecutor(max_workers=1) as pool:
                    retired = pool.submit(retire).result(timeout=30)
                apply_space_restore(lock_makerspace(space.pk, role="lock_only"), archive)
        # The retirement added its own audit entry and nothing else; the refused restore added nothing at all.
        added = [AuditLog.objects.get(pk=pk).action for label, pk in retired.keys() - before.keys()
                 if label == "audit.AuditLog"]
        assert added == ["encryption.dek_disabled"] and len(retired) == len(before) + 1
        assert {key: retired[key] for key in before} == before
        assert _key(space).status == "disabled" and fingerprint(space.pk) == retired
