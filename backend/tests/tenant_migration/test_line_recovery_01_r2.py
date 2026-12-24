"""line-recovery-01-r2 F3: tenant-migration producers never encrypt to a retired platform key (decision 2056)."""
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest

from apps.accounts.models import User
from apps.backup import platform_key_rotation
from apps.backup.age_recipients import fingerprint_for
from apps.backup.models_keys import BackupKeyFingerprint
from apps.backup.recipients_bech32 import convert_bits, encode
from apps.tenant_migration import admission, archive_envelope, selfhost_move
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest


def age_recipient(seed):
    return encode("age", convert_bits(bytes([seed]) * 32, 8, 5, pad=True))


PLATFORM, TARGET = age_recipient(1), age_recipient(2)


@pytest.fixture
def retired_platform_key(settings, monkeypatch):
    settings.BACKUP_AGE_RECIPIENT = PLATFORM.upper()  # canonicalised before the fingerprint check
    retired = {BackupKeyFingerprint.Kind.PLATFORM: {fingerprint_for(PLATFORM)}}
    monkeypatch.setattr(platform_key_rotation, "retired", lambda kind: retired.get(kind, set()))


def test_tenant_migration_archive_refuses_a_retired_platform_key_before_writing(retired_platform_key, monkeypatch, tmp_path):
    require_binary = Mock()
    monkeypatch.setattr(archive_envelope, "_require_binary", require_binary)
    output = tmp_path / "archive.tar.age"
    with pytest.raises(archive_envelope.MigrationArchiveError, match="rotated out"):
        archive_envelope.build_tenant_migration_archive(object(), output)
    require_binary.assert_not_called()
    assert not output.exists()


def test_tenant_migration_archive_still_names_a_missing_platform_key(settings, tmp_path):
    settings.BACKUP_AGE_RECIPIENT = ""
    with pytest.raises(archive_envelope.MigrationArchiveError, match="BACKUP_AGE_RECIPIENT is required"):
        archive_envelope.build_tenant_migration_archive(object(), tmp_path / "archive.tar.age")


def test_move_export_cannot_be_started_with_a_retired_platform_key(retired_platform_key):
    with pytest.raises(selfhost_move.MoveConflict) as raised:
        selfhost_move.canonical_one_shot_recipient(TARGET)
    assert raised.value.code == "platform_key_retired"
    assert raised.value.detail["code"] == "platform_key_retired"


def test_move_export_still_refuses_the_platform_key_as_the_target(settings, monkeypatch):
    settings.BACKUP_AGE_RECIPIENT = PLATFORM
    monkeypatch.setattr(platform_key_rotation, "retired", lambda kind: set())
    with pytest.raises(selfhost_move.ValidationError):
        selfhost_move.canonical_one_shot_recipient(PLATFORM.upper())
    assert selfhost_move.canonical_one_shot_recipient(TARGET) == (TARGET, fingerprint_for(TARGET))


def test_move_export_run_refuses_a_retired_platform_key_before_approving_or_writing(
    retired_platform_key, settings, monkeypatch, tmp_path,
):
    settings.BACKUP_OPS_DIR = str(tmp_path)
    move = SimpleNamespace(pk=uuid.uuid4(), status=SelfHostMoveRequest.Status.EXPORTING, makerspace=object(),
                           makerspace_id=7, export_attempt=None)
    rows = Mock()
    rows.select_related.return_value.filter.return_value.first.return_value = move
    monkeypatch.setattr(SelfHostMoveRequest, "objects", rows)
    monkeypatch.setattr(User, "objects", Mock(get=Mock(return_value=SimpleNamespace(pk=7))))
    monkeypatch.setattr(selfhost_move, "_require_superadmin", lambda actor: None)
    approve, closure, build = Mock(), Mock(), Mock()
    monkeypatch.setattr(admission, "approve_closure", approve)
    monkeypatch.setattr(admission, "compute_pending_closure", closure)
    monkeypatch.setattr(archive_envelope, "build_tenant_migration_archive", build)
    finished = []
    monkeypatch.setattr(selfhost_move, "_finish", lambda *args, **kwargs: finished.append((args, kwargs)))

    selfhost_move.run_export(move.pk, TARGET, 7)

    assert [kwargs.get("failure") for _args, kwargs in finished] == ["platform_key_retired"]
    approve.assert_not_called()
    closure.assert_not_called()
    build.assert_not_called()
    assert not (tmp_path / "selfhost-moves").exists()
