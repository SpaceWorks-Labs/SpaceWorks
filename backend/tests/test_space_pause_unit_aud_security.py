"""aud-security r3 R2, r4 R3: what a one-space backup stops and copies, without a database.

Outside ``tests/backup`` on purpose: the fixture of that folder needs ``os.O_NOFOLLOW``, so nothing there runs on Windows.
"""

import json
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import pytest
from django.core.cache import cache
from django.test import RequestFactory
from django.utils import timezone

from apps.backup import archive_builder, pause_answer, space_backup_schedule, space_pause, storage
from apps.backup.archive_objects import capture_objects
from apps.backup.archive_pictures import capture_space_objects
from apps.backup.middleware import DeploymentRecoveryGateMiddleware
from apps.backup.models import BackupArchive, DeploymentRecoveryState
from apps.tenant_migration import models_source_gate, source_gate_quiesce
from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError

QUIESCED = {"private": "quiesced", "public_image": "versioned"}
VERSIONED = {"private": "versioned", "public_image": "versioned"}


@pytest.fixture(autouse=True)
def fresh_cache():
    cache.delete("backup:copy-waits")
    yield
    cache.delete("backup:copy-waits")


def _modes(monkeypatch, modes):
    monkeypatch.setattr("apps.backup.archive_payload._storage_modes", lambda: modes)
    monkeypatch.setattr(archive_builder, "_storage_modes", lambda: modes)


# --- what people are told ---


@pytest.mark.parametrize("modes,mode,pause,stops", [
    (VERSIONED, "host", 0, "none"), (QUIESCED, "host", 15, "space"), (QUIESCED, "managed", 15, "server")])
def test_the_schedule_says_what_a_backup_really_stops(monkeypatch, settings, modes, mode, pause, stops):
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 900
    settings.SPACEWORKS_DEPLOYMENT_MODE = mode
    _modes(monkeypatch, modes)
    assert space_backup_schedule.backup_pause() == {"upload_pause_minutes": pause, "one_space_pause": stops}
    assert space_backup_schedule.upload_pause_minutes() == 15  # a move always waits


def test_a_storage_that_does_not_answer_is_shown_as_one_that_waits(monkeypatch, settings):
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 900

    def silent():
        raise RuntimeError("storage is down")

    monkeypatch.setattr("apps.backup.archive_payload._storage_modes", silent)
    assert space_pause.needed() is None
    assert space_backup_schedule.backup_pause()["upload_pause_minutes"] == 15


@pytest.mark.parametrize("drain", [0, 300, 599, 600, 900, 1800, 3600])
def test_a_night_reaches_as_many_spaces_with_a_wait_as_without(settings, drain):
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = drain
    ticks = 7 * 60 * 60 // space_backup_schedule.TICK_SECONDS
    busy = 1 + drain // space_backup_schedule.TICK_SECONDS  # a run holds its own tick and those of the wait
    usable = len(range(0, ticks, busy))  # the last run may start with fewer ticks left than that
    assert ticks * space_backup_schedule.spaces_per_tick() == 84
    assert usable * space_backup_schedule.spaces_per_tick(True) >= 84


def test_the_tick_length_is_the_one_in_the_beat_schedule():
    from django.conf import settings as live
    entry = live.CELERY_BEAT_SCHEDULE["scheduled-space-backups"]["schedule"]
    assert (len(entry.hour), sorted(entry.minute)) == (7, [0, 10, 20, 30, 40, 50])
    assert space_backup_schedule.TICK_SECONDS == 600


@pytest.mark.parametrize("restore,expected,retry", [
    (None, "A backup of this server is being made. Try again in about 11 minutes.", "660"),
    ("7f0c", "This deployment is temporarily unavailable for restore.", None)])
def test_the_503_names_the_backup_and_when_to_try_again(monkeypatch, settings, restore, expected, retry):
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = 900
    row = {"active_restore_id": restore, "updated_at": timezone.now() - timedelta(minutes=5, seconds=1)}
    fake = SimpleNamespace(filter=lambda **_: SimpleNamespace(values=lambda *_: SimpleNamespace(first=lambda: row)))
    monkeypatch.setattr(DeploymentRecoveryState, "objects", fake)
    response = DeploymentRecoveryGateMiddleware._refused("quiesced", RequestFactory().get("/api/v1/health"))
    assert response.status_code == 503 and expected in response.content.decode()
    assert response.headers.get("Retry-After") == retry


def test_a_mode_that_is_no_backup_never_claims_to_be_one():
    response = DeploymentRecoveryGateMiddleware._refused("unavailable", RequestFactory().get("/api/v1/health"))
    assert "backup" not in response.content.decode().lower()


def test_minutes_left_never_says_zero():
    assert pause_answer.minutes_left(timezone.now() - timedelta(hours=1)) == 1


# --- which switch a build uses ---


class _Stop(Exception):
    """Ends a build as soon as the copy starts."""


@pytest.mark.parametrize("modes,expected", [(VERSIONED, []), (QUIESCED, ["closed", "reopened"])])
def test_a_one_space_archive_never_stops_the_server(monkeypatch, modes, expected):
    steps = []

    @contextmanager
    def copying(_archive):
        steps.append("closed")
        try:
            yield
        finally:
            steps.append("reopened")

    def copy(*_args, **_more):
        raise _Stop

    _modes(monkeypatch, modes)
    monkeypatch.setattr("apps.backup.cloud_operations.require_managed_tenant_capture", lambda: None)
    monkeypatch.setattr(archive_builder.age_recipients, "selection_for", lambda _archive: [])
    monkeypatch.setattr(archive_builder, "_require_binary", lambda _command: None)
    monkeypatch.setattr(archive_builder, "_set_backup_quiescence", lambda _on: pytest.fail("the whole server stopped"))
    monkeypatch.setattr(space_pause, "copying", copying)
    monkeypatch.setattr(archive_builder, "_snapshot_payload", copy)
    with pytest.raises(_Stop):
        archive_builder.build_archive(BackupArchive(scope="makerspace", makerspace_id=1))
    assert steps == expected


# --- a picture that went, and a slow neighbour (aud-security r4 R3) ---


def _tenant(tmp_path):
    (tmp_path / "tenant").mkdir()
    rows = [{"model": "makerspaces.memberprofile", "pk": pk, "fields": {"avatar_key": key, "headline": "Maker"}}
            for pk, key in ((1, "account/1/old.png"), (2, "account/2/kept.png"), (3, ""))]
    (tmp_path / "tenant" / "makerspaces_memberprofile.json").write_text(json.dumps(rows), encoding="utf-8")
    facts = {"makerspace_id": 1, "module_key": ""}
    return {"private": {"evidence/photo.jpg": facts}, "public_image": {
        "account/1/old.png": facts, "account/2/kept.png": facts, "inventory/1/drill.png": facts}}


def _files(monkeypatch, *lost):
    def download(bucket, key, destination, *, versioned):
        if key in lost:
            raise storage.BackupObjectMissing("Storage object was not found.")
        return {"key": key, "size": 1, "sha256": "0"}

    monkeypatch.setattr(storage, "download_object", download)


def test_a_picture_changed_during_the_copy_is_named_and_left_empty(monkeypatch, tmp_path):
    keys = _tenant(tmp_path)
    _files(monkeypatch, "account/1/old.png")
    manifest, gone = capture_space_objects(tmp_path, keys, VERSIONED, capture_objects, [])
    assert gone == [{"bucket_kind": "public_image", "key": "account/1/old.png", "reason": "picture no longer there"}]
    assert {item["key"] for item in manifest} == {"evidence/photo.jpg", "account/2/kept.png", "inventory/1/drill.png"}
    rows = json.loads((tmp_path / "tenant" / "makerspaces_memberprofile.json").read_text(encoding="utf-8"))
    assert [row["fields"]["avatar_key"] for row in rows] == ["", "account/2/kept.png", ""]
    assert {row["fields"]["headline"] for row in rows} == {"Maker"}


def test_a_project_picture_the_account_took_over_is_left_empty_too(monkeypatch, tmp_path):
    """B08-r3 F5: the older project row still names a file its owner may delete."""
    keys = _tenant(tmp_path)
    keys["public_image"]["member/1/lamp.png"] = {"makerspace_id": 1, "module_key": ""}
    path = tmp_path / "tenant" / "makerspaces_memberproject.json"
    path.write_text(json.dumps([{"model": "makerspaces.memberproject", "pk": 4, "fields": {
        "title": "Lamp", "image_key": "member/1/lamp.png"}}]), encoding="utf-8")
    _files(monkeypatch, "member/1/lamp.png")
    _manifest, gone = capture_space_objects(tmp_path, keys, VERSIONED, capture_objects, [])
    assert [fact["key"] for fact in gone] == ["member/1/lamp.png"]
    assert json.loads(path.read_text(encoding="utf-8"))[0]["fields"] == {"title": "Lamp", "image_key": ""}


@pytest.mark.parametrize("lost", ["evidence/photo.jpg", "inventory/1/drill.png"])
def test_any_other_missing_file_is_listed_not_blanked(monkeypatch, tmp_path, lost):
    keys = _tenant(tmp_path)
    _files(monkeypatch, lost)
    absent = []
    _manifest, gone = capture_space_objects(tmp_path, keys, VERSIONED, capture_objects, absent)
    # Not a person's picture: no row is emptied, the backup lists it as missing (decision 2459).
    assert gone == [] and [item["key"] for item in absent] == [lost]


def test_a_picture_that_cannot_be_read_still_fails_the_copy(monkeypatch, tmp_path):
    keys = _tenant(tmp_path)

    def broken(*_args, **_kwargs):
        raise storage.BackupStorageError("Could not capture storage object.")

    monkeypatch.setattr(storage, "download_object", broken)
    with pytest.raises(storage.BackupStorageError):
        capture_space_objects(tmp_path, keys, VERSIONED, capture_objects, [])


class _Gate(SimpleNamespace):
    def save(self, update_fields):
        self.saved = update_fields


@pytest.mark.parametrize("change,kept", [
    ({}, True), ({"fencing_token": 8}, False), ({"owner_id": "other"}, False), ({"state": "open"}, False)])
def test_a_lease_that_ran_out_is_renewed_only_while_the_space_stayed_closed(monkeypatch, settings, change, kept):
    settings.TENANT_MIGRATION_GATE_LEASE_SECONDS = 7200
    ended = timezone.now() - timedelta(minutes=5)
    gate = _Gate(**{"owner_id": "me", "fencing_token": 7, "state": "quiesced", "lease_expires_at": ended, **change})
    monkeypatch.setattr(source_gate_quiesce, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(source_gate_quiesce, "_gate_for_update", lambda _pk: SimpleNamespace(first=lambda: gate))
    lease = SimpleNamespace(makerspace_id=1, owner_id="me", fencing_token=7)
    if kept:
        source_gate_quiesce.renew_closed(lease)
        assert gate.lease_expires_at > timezone.now() + timedelta(minutes=119)
    else:
        with pytest.raises(SourceMigrationOwnershipError):
            source_gate_quiesce.renew_closed(lease)
        assert gate.lease_expires_at == ended


def test_every_waiting_space_is_renewed_before_each_copy(monkeypatch):
    renewed, reopened = [], []
    leases = {number: SimpleNamespace(makerspace_id=number) for number in (1, 2, 3)}

    def renew(lease):
        renewed.append(lease.makerspace_id)
        if lease.makerspace_id == 3:
            raise SourceMigrationOwnershipError("taken over")

    monkeypatch.setattr(space_pause, "_require_normal", lambda: None)
    monkeypatch.setattr(space_pause, "_close", lambda archive: leases[archive.makerspace_id])
    monkeypatch.setattr(space_pause, "lease_is_live", lambda: False)  # no killed worker's lease
    # The real wait-and-mark step runs; only its gate rows, its sleep and the mark itself are stood in.
    gates = mock.MagicMock()
    gates.objects.filter.return_value.values_list.return_value = [timezone.now()]
    still = []
    monkeypatch.setattr(models_source_gate, "SourceMigrationGate", gates)
    monkeypatch.setattr(space_pause, "_wait", lambda seconds: None)
    monkeypatch.setattr(source_gate_quiesce, "mark_quiesced", lambda lease, *, actor=None: still.append(lease.makerspace_id))
    monkeypatch.setattr(space_pause, "_reopen", lambda lease: reopened.append(lease.makerspace_id))
    monkeypatch.setattr(source_gate_quiesce, "renew_closed", renew)
    archives = [SimpleNamespace(makerspace_id=number) for number in (1, 2, 3)]
    with space_pause.together(archives):
        with space_pause.copying(archives[0]):
            assert renewed == [1, 2, 3]  # the space that was taken over does not stop this copy
        with space_pause.copying(archives[1]):
            assert renewed == [1, 2, 3, 2, 3]
        with pytest.raises(SourceMigrationOwnershipError), space_pause.copying(archives[2]):
            pytest.fail("copied a space that this run no longer holds")
    assert still == [1, 2, 3]  # each closed space was marked still before its copy
    assert reopened == [1, 2, 3]
