"""Decision 2476: a space that cannot start its nightly never keeps the others from theirs, and is named."""

from contextlib import nullcontext
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import services_archives, space_pause
from apps.backup.models import BackupArchive, PlatformBackupSettings
from apps.backup.operation_lock import OperationLockUnavailable
from apps.backup.space_backup_schedule import run_due_space_backups
from apps.integrations.operational_notice_settings import render
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def nightly_on(monkeypatch):
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: False)
    # The host lock itself is not under test here and does not open on Windows.
    monkeypatch.setattr("apps.backup.services_archives._archive_operation", nullcontext)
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

        def fails_to_hold(lease):
            if lease.makerspace_id in broken:
                raise KeyError("settle")
            return mark(lease)

        monkeypatch.setattr(source_gate_quiesce, "mark_quiesced", fails_to_hold)
    _claims(monkeypatch, {pk: KeyError("claim") for pk in broken})

    assert run_due_space_backups(limit=3) == 1
    assert (healthy.pk, "available") in _states()
