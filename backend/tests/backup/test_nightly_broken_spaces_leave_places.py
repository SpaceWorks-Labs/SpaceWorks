"""Spaces whose nightly breaks before it starts never keep the places of every tick."""

from contextlib import nullcontext
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.backup.models import BackupArchive, PlatformBackupSettings
from apps.backup.operation_lock import OperationLockUnavailable
from apps.backup.space_backup_schedule import run_due_space_backups
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def nightly_on(monkeypatch):
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: False)
    # The host lock itself is not under test here and does not open on Windows.
    monkeypatch.setattr("apps.backup.services_archives._archive_operation", nullcontext)
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})


def _build(monkeypatch, broken, error):
    def build(archive_id):
        if BackupArchive.objects.get(pk=archive_id).makerspace_id in broken:
            raise error
        BackupArchive.objects.filter(pk=archive_id).update(
            status="available", completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=7))
        return BackupArchive.objects.get(pk=archive_id)

    monkeypatch.setattr("apps.backup.services_archives._run_guarded_archive", build)


def _spaces():
    return [Makerspace.objects.create(name=slug.title(), slug=slug) for slug in ("one", "two", "three")]


def test_two_broken_spaces_end_as_failed_and_the_third_is_built_on_the_next_tick(monkeypatch):
    first, second, healthy = _spaces()
    _build(monkeypatch, {first.pk, second.pk}, KeyError("unexpected"))

    assert run_due_space_backups(limit=2) == 0
    assert set(BackupArchive.objects.values_list("makerspace_id", "status")) == {
        (first.pk, "failed"), (second.pk, "failed")}
    assert run_due_space_backups(limit=2) == 1
    assert BackupArchive.objects.get(status="available").makerspace_id == healthy.pk


def test_a_busy_lock_leaves_the_rows_waiting(monkeypatch):
    first, second, _third = _spaces()
    _build(monkeypatch, {first.pk, second.pk}, OperationLockUnavailable("busy"))

    assert run_due_space_backups(limit=2) == 0
    assert set(BackupArchive.objects.values_list("status", flat=True)) == {"pending"}
