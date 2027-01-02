"""Decision 2476: a space that cannot start its nightly never keeps the others from theirs, and is named."""

import contextvars
import uuid
from contextlib import contextmanager, nullcontext
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import nightly_turns, services_archives, space_pause
from apps.backup.models import BackupArchive, BackupLease, PlatformBackupSettings
from apps.backup.operation_lock import OperationLockUnavailable
from apps.backup.services import create_archive
from apps.backup.space_backup_schedule import DUE_SINCE, run_due_space_backups
from apps.integrations.operational_notice_settings import render
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def nightly_on(monkeypatch):
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: False)
    # The host lock itself is not under test here and does not open on Windows.
    monkeypatch.setattr("apps.backup.services_archives._archive_operation", nullcontext)
    monkeypatch.setattr("apps.backup.nightly_turns.deployment_operation_lock", nullcontext)
    cache.delete(DUE_SINCE)
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})


def _spaces(slugs=("one", "two", "three")):
    return [Makerspace.objects.create(name=slug.title(), slug=slug) for slug in slugs]


def _claims(monkeypatch, broken):
    """The real guarded run up to the claim: ``broken`` maps a space to what its claim raises; the rest are built."""
    def claim(archive_id, holder):
        space_id = BackupArchive.objects.get(pk=archive_id).makerspace_id
        if space_id in broken:
            raise broken[space_id]
        BackupArchive.objects.filter(pk=archive_id).update(
            status="available", completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=7))
        return None

    monkeypatch.setattr(services_archives, "_claim_archive", claim)
    monkeypatch.setattr(services_archives, "_claim_lease", lambda holder: True)
    monkeypatch.setattr(services_archives, "_release_lease", lambda holder: None)


def _states():
    return {(row.makerspace_id, row.status) for row in BackupArchive.objects.all()}


def test_two_stuck_spaces_never_stand_before_a_healthy_one_and_end_after_three_tries(monkeypatch):
    first, second, healthy = _spaces()
    _claims(monkeypatch, {first.pk: KeyError("claim"), second.pk: ValueError("claim")})

    assert run_due_space_backups(limit=2) == 0
    assert _states() == {(first.pk, "pending"), (second.pk, "pending")}
    assert run_due_space_backups(limit=2) == 1  # the space not tried tonight goes first
    assert (healthy.pk, "available") in _states()
    for _tick in range(2):
        run_due_space_backups(limit=2)
    assert _states() == {(first.pk, "failed"), (second.pk, "failed"), (healthy.pk, "available")}
    alerts = AuditLog.objects.filter(action="operations.failure_alerted")
    assert {render(alert, "space_backup_failed")["subject"] for alert in alerts} == {
        "Backup of One failed", "Backup of Two failed"}


def test_a_worker_that_dies_before_the_claim_leaves_the_row_and_the_third_death_ends_it(monkeypatch):
    first, second = _spaces(("one", "two"))
    _claims(monkeypatch, {first.pk: KeyboardInterrupt()})

    def dies():
        with pytest.raises(KeyboardInterrupt):
            run_due_space_backups(limit=1)
        return BackupArchive.objects.get(makerspace=first).status

    assert dies() == "pending"
    assert run_due_space_backups(limit=1) == 1  # the other space has its turn before the dead one comes again
    assert (second.pk, "available") in _states()
    assert dies() == "pending"
    assert dies() == "failed"


def test_a_busy_lock_is_no_attempt(monkeypatch):
    _spaces()

    def busy(archive_id):
        raise OperationLockUnavailable("busy")

    monkeypatch.setattr(services_archives, "_run_guarded_archive", busy)
    for _tick in range(4):
        assert run_due_space_backups(limit=2) == 0
    assert set(BackupArchive.objects.values_list("status", flat=True)) == {"pending"}


@pytest.mark.parametrize("step", ["_close", "_settle"])
def test_spaces_that_cannot_be_closed_leave_the_others_to_be_copied(monkeypatch, step):
    first, second, healthy = _spaces()
    broken = {first.pk, second.pk}
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: True)
    monkeypatch.setattr(space_pause, "_wait", lambda seconds: None)
    close = space_pause._close

    def fails_to_close(archive):
        if archive.makerspace_id in broken:
            raise KeyError("close")
        return close(archive)

    if step == "_close":
        monkeypatch.setattr(space_pause, "_close", fails_to_close)
    else:
        from apps.tenant_migration import source_gate_quiesce
        mark = source_gate_quiesce.mark_quiesced

        def fails_to_hold(lease, **kwargs):
            if lease.makerspace_id in broken:
                raise KeyError("settle")
            return mark(lease, **kwargs)

        monkeypatch.setattr(source_gate_quiesce, "mark_quiesced", fails_to_hold)
    _claims(monkeypatch, {pk: KeyError("claim") for pk in broken})

    assert run_due_space_backups(limit=3) == 1
    assert (healthy.pk, "available") in _states()


def test_a_lease_left_by_a_killed_worker_is_no_attempt(monkeypatch):
    _spaces()
    BackupLease.objects.update_or_create(name="deployment-backup", defaults={
        "holder": uuid.uuid4(), "leased_until": timezone.now() + timedelta(hours=2)})
    for _tick in range(5):
        assert run_due_space_backups(limit=3) == 0
    assert set(BackupArchive.objects.values_list("status", flat=True)) == {"pending"}
    assert {row.manifest.get("attempts", 0) for row in BackupArchive.objects.all()} == {0}


def _one_lock(monkeypatch):
    """The deployment lock as the host has it: held by one run, reentrant inside that run only."""
    held = []

    @contextmanager
    def lock():
        if services_archives._operation_held.get():
            yield
            return
        if held:
            raise OperationLockUnavailable("busy")
        held.append(True)
        try:
            yield
        finally:
            held.pop()

    monkeypatch.setattr(services_archives, "_archive_operation", lock)
    monkeypatch.setattr(nightly_turns, "deployment_operation_lock", lock)


def test_a_tick_during_the_wait_of_a_third_try_neither_counts_nor_ends_it(monkeypatch):
    space, = _spaces(("one",))
    _one_lock(monkeypatch)
    _claims(monkeypatch, {})
    row = create_archive(None, scope=BackupArchive.Scope.MAKERSPACE, makerspace=space,
                         trigger=BackupArchive.Trigger.NIGHTLY)
    BackupArchive.objects.filter(pk=row.pk).update(
        manifest={"attempts": 2, "attempted_at": timezone.now().isoformat()})
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: True)
    outside, seen = contextvars.copy_context(), []

    def another_tick(_seconds):
        if not seen:
            seen.append(None)
            outside.run(run_due_space_backups)
            row.refresh_from_db()
            seen.append((row.status, row.manifest["attempts"]))

    monkeypatch.setattr(space_pause, "_wait", another_tick)
    assert run_due_space_backups() == 1
    assert seen[1] == ("pending", 3)


def test_a_space_out_of_tries_after_failed_nights_is_audited_as_failing_repeatedly(monkeypatch):
    space, = _spaces(("one",))
    _one_lock(monkeypatch)
    long_ago = timezone.now() - timedelta(days=3)
    for number in range(2):
        old = BackupArchive.objects.create(scope="makerspace", makerspace=space, trigger="nightly", status="failed",
                                           object_key=f"backup-archives/makerspace/old-{number}.tar.age")
        BackupArchive.objects.filter(pk=old.pk).update(created_at=long_ago, completed_at=long_ago)
    _claims(monkeypatch, {space.pk: KeyError("claim")})
    for _tick in range(3):
        run_due_space_backups()
    assert AuditLog.objects.filter(action="backup.nightly_repeated_failure", makerspace=space).count() == 1


def _a_night_later():
    cache.set(DUE_SINCE, {pk: first - timedelta(hours=13) for pk, first in (cache.get(DUE_SINCE) or {}).items()})


def _never_built(monkeypatch):
    _claims(monkeypatch, {})
    monkeypatch.setattr(services_archives, "_claim_lease", lambda holder: False)


def _alerts():
    return AuditLog.objects.filter(action="operations.failure_alerted")


def _recoveries():
    return AuditLog.objects.filter(action="operations.failure_recovered").count()


def test_spaces_without_a_turn_for_a_whole_night_are_told_once_for_the_server(monkeypatch):
    _spaces()
    _never_built(monkeypatch)
    for _tick in range(3):
        run_due_space_backups()
    assert not _alerts().exists()  # not late before their night is over
    _a_night_later()
    for _tick in range(3):
        run_due_space_backups()
    assert [alert.meta["cause"] for alert in _alerts()] == ["spaces_missed"]
    assert "no automatic backup" in render(_alerts()[0], "backup_failed")["text"]
    monkeypatch.setattr(services_archives, "_claim_lease", lambda holder: True)
    for _tick in range(2):
        run_due_space_backups(limit=3)
    assert _recoveries() == 1


def test_switching_the_nightlies_off_closes_the_alert_and_on_again_starts_a_new_night(monkeypatch):
    _spaces(("one",))
    _never_built(monkeypatch)
    run_due_space_backups()
    _a_night_later()
    run_due_space_backups()
    PlatformBackupSettings.objects.update(automatic_backups_enabled=False)
    run_due_space_backups()
    assert _recoveries() == 1
    PlatformBackupSettings.objects.update(automatic_backups_enabled=True)
    run_due_space_backups()
    assert _alerts().count() == 1


def test_a_reopened_space_is_not_late_before_its_night(monkeypatch):
    space, = _spaces(("one",))
    _never_built(monkeypatch)
    run_due_space_backups()
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    run_due_space_backups()
    Makerspace.objects.filter(pk=space.pk).update(archived_at=None)
    _a_night_later()
    run_due_space_backups()
    assert not _alerts().exists()


def test_a_lease_left_behind_keeps_spaces_open_where_a_backup_has_to_wait(monkeypatch):
    _spaces()
    _one_lock(monkeypatch)
    closed = []
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: True)
    monkeypatch.setattr(space_pause, "_close", lambda archive: closed.append(archive))
    BackupLease.objects.update_or_create(name="deployment-backup", defaults={
        "holder": uuid.uuid4(), "leased_until": timezone.now() + timedelta(hours=2)})
    for _tick in range(5):
        assert run_due_space_backups(limit=3) == 0
    assert not closed
    assert set(BackupArchive.objects.values_list("status", flat=True)) == {"pending"}
    assert {row.manifest.get("attempts", 0) for row in BackupArchive.objects.all()} == {0}
