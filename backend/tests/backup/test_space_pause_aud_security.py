"""aud-security r3 R2: a backup stops only what its copy needs, and says so."""

from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.backup import archive_builder, pause_answer, services_archives, space_backup_schedule, space_pause
from apps.backup.build_errors import BackupBuildError
from apps.backup.middleware import DeploymentRecoveryGateMiddleware
from apps.backup.models import BackupArchive, DeploymentRecoveryState, PlatformBackupSettings
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import assert_write_allowed
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.return_helpers import make_user
from tests.stage4.helpers import bearer_client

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
    usable = ticks // (1 + drain // space_backup_schedule.TICK_SECONDS)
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

    def copy(*_args):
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


# --- the gate itself (PostgreSQL) ---


def _space(slug):
    return Makerspace.objects.create(name=slug.title(), slug=slug)


def _archive(space):
    return BackupArchive.objects.create(scope="makerspace", makerspace=space, trigger="nightly",
                                        object_key=f"backup-archives/makerspace/{space.slug}.tar.age")


def _state(space):
    return SourceMigrationGate.objects.get(makerspace=space).state


@pytest.fixture
def waits(monkeypatch, settings):
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 900
    seen = []
    monkeypatch.setattr(space_pause, "_wait", lambda seconds: seen.append(seconds))
    monkeypatch.setattr(services_archives, "deployment_operation_lock", lambda: nullcontext())
    return seen


@pytest.mark.django_db(transaction=True)
def test_only_changes_in_the_copied_space_wait(waits):
    copied, other = _space("pause-copied"), _space("pause-other")
    archive = _archive(copied)
    client = bearer_client(make_user("pause-root", role=User.Role.SUPERADMIN))

    def add_item(space):
        return client.post(reverse("admin-inventory", args=[space.pk]), {"name": "Drill"}, format="json")

    with space_pause.copying(archive):
        assert _state(copied) == "quiesced" and len(waits) == 1 and 890 < waits[0] <= 900
        assert DeploymentRecoveryState.load().mode == "normal"
        assert client.get(reverse("admin-inventory", args=[copied.pk])).status_code == 200
        assert add_item(other).status_code not in (423, 503)
        with pytest.raises(SourceMigrationGateClosed, match="A backup of this space is being made") as refused:
            assert_write_allowed(copied.pk)
        assert refused.value.purpose == "backup"
        answer = add_item(copied)
        assert (answer.status_code, answer.json()["purpose"]) == (423, "backup")
    assert _state(copied) == "open"
    assert add_item(copied).status_code not in (423, 503)


@pytest.mark.django_db(transaction=True)
def test_a_space_opens_again_after_a_failed_copy_and_a_failed_wait(monkeypatch, waits):
    space = _space("pause-failed")
    with pytest.raises(_Stop), space_pause.copying(_archive(space)):
        raise _Stop
    assert _state(space) == "open"

    def broken(_seconds):
        raise _Stop

    monkeypatch.setattr(space_pause, "_wait", broken)
    with pytest.raises(_Stop), space_pause.copying(_archive_again(space)):
        pytest.fail("the copy ran")
    assert _state(space) == "open"


def _archive_again(space):
    return BackupArchive.objects.create(scope="makerspace", makerspace=space, trigger="on_demand",
                                        object_key=f"backup-archives/makerspace/{space.slug}-2.tar.age")


@pytest.mark.django_db(transaction=True)
def test_two_due_spaces_of_one_tick_wait_once(monkeypatch, waits):
    spaces = [_space("pause-one"), _space("pause-two")]
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})
    monkeypatch.setattr(space_pause, "needed", lambda: True)
    states = []

    def run(archive_id):
        archive = BackupArchive.objects.get(pk=archive_id)
        with space_pause.copying(archive):
            states.append([_state(space) for space in spaces])
        BackupArchive.objects.filter(pk=archive_id).update(status="available", completed_at=timezone.now())
        archive.refresh_from_db()
        return archive

    monkeypatch.setattr("apps.backup.services.run_archive", run)
    assert space_backup_schedule.run_due_space_backups() == 2
    assert len(waits) == 1
    assert states[0] == ["quiesced", "quiesced"] and states[1].count("open") == 1  # each opens after its own copy
    assert [_state(space) for space in spaces] == ["open", "open"]


@pytest.mark.django_db(transaction=True)
def test_a_space_in_a_move_is_left_alone_and_the_others_go_on(waits):
    from apps.tenant_migration.source_gate import claim

    moving, free = _space("pause-moving"), _space("pause-free")
    claim(moving, None)
    held, wanted = _archive(moving), _archive(free)
    with space_pause.together([held, wanted]):
        with pytest.raises(BackupBuildError, match="working on this space"), space_pause.copying(held):
            pytest.fail("copied a space that is moving")
        with space_pause.copying(wanted):
            assert _state(free) == "quiesced"
    assert _state(moving) == "draining" and _state(free) == "open"


@pytest.mark.django_db(transaction=True)
def test_a_killed_backup_does_not_leave_its_space_closed(monkeypatch, waits):
    monkeypatch.setattr(space_pause, "deployment_operation_lock", lambda: nullcontext())
    space = _space("pause-killed")
    space_pause._close(_archive(space))
    with space_pause.together([]):
        space_pause.reopen_abandoned()
        assert _state(space) == "draining"  # a running backup closed it on purpose
    space_pause.reopen_abandoned_when_idle()
    assert _state(space) == "open"


@pytest.mark.django_db(transaction=True)
def test_no_space_closes_while_a_restore_holds_the_server(waits):
    state = DeploymentRecoveryState.load()
    state.mode = "quiesced"
    state.save(update_fields=("mode",))
    space = _space("pause-restore")
    with pytest.raises(BackupBuildError), space_pause.copying(_archive(space)):
        pytest.fail("the copy ran")
    assert not SourceMigrationGate.objects.filter(makerspace=space).exclude(state="open").exists()


@pytest.mark.django_db
def test_the_schedule_counts_the_spaces_a_night_did_not_reach(monkeypatch):
    monkeypatch.setattr(space_pause, "needed", lambda: False)
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})
    reached, missed = _space("night-reached"), _space("night-missed")
    _space("night-new")  # younger than a night: nothing was missed yet
    Makerspace.objects.filter(pk__in=[reached.pk, missed.pk]).update(created_at=timezone.now() - timedelta(days=9))
    for space, hours in ((reached, 5), (missed, 33)):
        BackupArchive.objects.filter(pk=_archive(space).pk).update(
            status="available", completed_at=timezone.now() - timedelta(hours=hours))
    assert space_backup_schedule.schedule_overview()["spaces_missed"] == 1
    PlatformBackupSettings.objects.update(automatic_backups_enabled=False)
    assert space_backup_schedule.schedule_overview()["spaces_missed"] == 0
