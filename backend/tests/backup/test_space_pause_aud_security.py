"""aud-security r3 R2: a backup stops only what its copy needs: the gate itself (PostgreSQL)."""

from contextlib import nullcontext
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.backup import services_archives, space_backup_schedule, space_pause
from apps.backup.build_errors import BackupBuildError
from apps.backup.models import BackupArchive, DeploymentRecoveryState, PlatformBackupSettings
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import assert_write_allowed
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.return_helpers import make_user
from tests.stage4.helpers import bearer_client


class _Stop(Exception):
    """Ends a copy."""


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
        BackupArchive.objects.filter(pk=archive_id).update(
            status="available", completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=7))
        archive.refresh_from_db()
        return archive

    monkeypatch.setattr("apps.backup.services.run_archive", run)
    assert space_backup_schedule.run_due_space_backups() == 2
    assert len(waits) == 1
    assert states[0] == ["quiesced", "quiesced"] and states[1].count("open") == 1  # each opens after its own copy
    assert [_state(space) for space in spaces] == ["open", "open"]


@pytest.mark.django_db(transaction=True)
def test_a_first_copy_of_two_hours_does_not_cost_the_second_space_its_backup(waits):
    first, second = _space("pause-slow"), _space("pause-next")
    archives = [_archive(first), _archive(second)]
    with space_pause.together(archives):
        with space_pause.copying(archives[0]):
            SourceMigrationGate.objects.filter(makerspace=second).update(  # as if two hours had gone by
                lease_expires_at=timezone.now() - timedelta(minutes=1))
        with space_pause.copying(archives[1]):
            assert _state(second) == "quiesced"
            assert SourceMigrationGate.objects.get(makerspace=second).lease_expires_at > timezone.now()
    assert [_state(first), _state(second)] == ["open", "open"]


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
            status="available", completed_at=timezone.now() - timedelta(hours=hours),
            expires_at=timezone.now() + timedelta(days=7))
    assert space_backup_schedule.schedule_overview()["spaces_missed"] == 1
    PlatformBackupSettings.objects.update(automatic_backups_enabled=False)
    assert space_backup_schedule.schedule_overview()["spaces_missed"] == 0


@pytest.mark.django_db(transaction=True)
def test_a_space_that_cannot_be_reopened_does_not_keep_the_others_closed(monkeypatch, waits):
    from apps.operations import sweep_isolation

    monkeypatch.setattr(space_pause, "deployment_operation_lock", lambda: nullcontext())
    spaces = [_space(f"pause-stuck-{number}") for number in range(3)]
    for space in spaces:
        space_pause._close(_archive(space))
    real = space_pause._release_dead

    def release(lease):
        if lease.makerspace_id == spaces[1].pk:
            raise RuntimeError("broken space")
        real(lease)

    monkeypatch.setattr(space_pause, "_release_dead", release)
    with sweep_isolation.collect() as failures:
        space_pause.reopen_abandoned_when_idle()
    assert failures.summary == "failed=1 job=backup.abandoned_pause first_error=RuntimeError"
    assert [_state(space) for space in spaces] == ["open", "draining", "open"]
