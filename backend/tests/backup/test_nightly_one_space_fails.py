"""One space that fails in an unexpected way never costs the spaces behind it their nightly backup."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.backup import services
from apps.backup.models import BackupArchive, PlatformBackupSettings
from apps.backup.space_backup_schedule import run_due_space_backups
from apps.makerspaces.models import Makerspace
from apps.operations.sweep_isolation import collect

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def nightly_on(monkeypatch):
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: False)
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})


def _spaces():
    return [Makerspace.objects.create(name=slug.title(), slug=slug) for slug in ("one", "two", "three")]


def _complete(archive_id):
    BackupArchive.objects.filter(pk=archive_id).update(
        status="available", completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=7))
    return BackupArchive.objects.get(pk=archive_id)


@pytest.mark.parametrize("step", ["create_archive", "run_archive"])
def test_the_spaces_behind_a_failing_one_are_still_backed_up(monkeypatch, step):
    first, broken, third = _spaces()
    create = services.create_archive

    def fails_on_create(actor, **kwargs):
        if kwargs["makerspace"].pk == broken.pk:
            raise KeyError("unexpected")
        return create(actor, **kwargs)

    def fails_on_run(archive_id):
        if BackupArchive.objects.get(pk=archive_id).makerspace_id == broken.pk:
            raise KeyError("unexpected")
        return _complete(archive_id)

    monkeypatch.setattr("apps.backup.services.run_archive", fails_on_run if step == "run_archive" else _complete)
    if step == "create_archive":
        monkeypatch.setattr("apps.backup.services.create_archive", fails_on_create)
    with collect() as failures:
        assert run_due_space_backups(limit=3) == 2
    assert set(BackupArchive.objects.filter(status="available").values_list("makerspace_id", flat=True)) == {
        first.pk, third.pk}
    assert (failures.count, failures.job, failures.error) == (1, "backup.nightly_space", "KeyError")


def test_a_space_that_cannot_be_started_gives_its_place_to_the_next(monkeypatch):
    first, _second, _third = _spaces()
    create = services.create_archive

    def fails_for_the_first(actor, **kwargs):
        if kwargs["makerspace"].pk == first.pk:
            raise KeyError("unexpected")
        return create(actor, **kwargs)

    monkeypatch.setattr("apps.backup.services.create_archive", fails_for_the_first)
    monkeypatch.setattr("apps.backup.services.run_archive", _complete)
    assert run_due_space_backups(limit=2) == 2
