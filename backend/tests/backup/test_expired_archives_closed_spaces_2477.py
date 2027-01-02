"""Decision 2477: an expired backup ends in a closed space too; only a move that still runs makes it wait."""
import ast
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import services_access
from apps.backup.models import BackupArchive
from apps.backup.services import purge_expired_archives
from apps.makerspaces.models import Makerspace
from apps.operations.sweep_isolation import collect
from apps.tenant_migration.models import SourceMigrationGate as Gate
from tests.backup.test_archive_last_good_kept import _archive, _space, no_bytes  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_backup]


def _world(slug):
    """A space with an expired backup and the newer one that replaces it."""
    space = _space(slug)
    old = _archive(space, days=40)
    _archive(space, days=0)
    return space, old


def _freeze(space, state="quiesced", *, purpose="migration", lease=timedelta(minutes=10)):
    now = timezone.now()
    Gate.objects.update_or_create(makerspace=space, defaults={
        "state": state, "purpose": purpose, "owner_id": Gate.new_owner_id(), "heartbeat_at": now,
        "lease_expires_at": now + lease})


def _pruned(space):
    return AuditLog.objects.filter(makerspace=space, action="backup.archive_pruned").count()


def _kept(archive):
    return BackupArchive.objects.filter(pk=archive.pk).exists()


def test_every_closed_space_is_cleaned_up_and_a_running_move_waits_alone():
    paused, paused_old = _world("expired-paused")
    Makerspace.objects.filter(pk=paused.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    archived, archived_old = _world("expired-archived")
    Makerspace.objects.filter(pk=archived.pk).update(archived_at=timezone.now())
    moved, moved_old = _world("expired-moved")
    _freeze(moved, "migrated_out")
    moving, moving_old = _world("expired-moving")  # before the next ones in turn
    _freeze(moving)
    stalled, stalled_old = _world("expired-stalled")
    _freeze(stalled, lease=-timedelta(seconds=1))
    last, last_old = _world("expired-open")

    with collect() as failures:
        assert purge_expired_archives() == 5
    assert failures.count == 0
    assert _kept(moving_old) and _pruned(moving) == 0
    for space, old in ((paused, paused_old), (archived, archived_old), (moved, moved_old),
                       (stalled, stalled_old), (last, last_old)):
        assert not _kept(old) and _pruned(space) == 1

    _freeze(moving, "migrated_out")  # the move ended, so the next run keeps the promise
    assert purge_expired_archives() == 1
    assert not _kept(moving_old) and _pruned(moving) == 1


@pytest.mark.parametrize("state, purpose, waits", [
    ("draining", "migration", True), ("quiesced", "copy_capture", True), ("quiesced", "backup", False)])
def test_which_freezes_make_it_wait(state, purpose, waits):
    space, old = _world(f"expired-{state}-{purpose.replace('_', '-')}")
    _freeze(space, state, purpose=purpose)
    assert purge_expired_archives() == int(not waits)
    assert _kept(old) is waits


def test_a_move_that_starts_after_the_choice_is_seen_under_the_gate_lock(monkeypatch):
    space, old = _world("expired-meanwhile")
    asked = []

    def started_meanwhile(space_id):
        asked.append(space_id)
        _freeze(space)
        return True

    monkeypatch.setattr(services_access, "try_acquire_shared", started_meanwhile)
    assert purge_expired_archives() == 0
    assert asked == [space.pk] and _kept(old) and _pruned(space) == 0


def test_a_space_whose_gate_is_busy_is_left_for_the_next_run(monkeypatch):
    busy, busy_old = _world("expired-busy")
    free, free_old = _world("expired-free")
    with monkeypatch.context() as patch, collect() as failures:
        patch.setattr(services_access, "try_acquire_shared", lambda space_id: space_id != busy.pk)
        assert purge_expired_archives() == 1
    assert failures.count == 0
    assert _kept(busy_old) and not _kept(free_old) and _pruned(free) == 1
    assert purge_expired_archives() == 1
    assert not _kept(busy_old)


def test_only_the_daily_expiry_reaches_the_exempted_function():
    """The write admission exemption names `_purge_archive`, so nothing a person starts may call it."""
    root = Path(services_access.__file__).resolve().parents[1]
    callers = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "_purge_archive" not in text:
            continue
        for function in ast.walk(ast.parse(text)):
            if isinstance(function, ast.FunctionDef) and any(
                    isinstance(node, (ast.Name, ast.Attribute)) and "_purge_archive" in (
                        getattr(node, "id", None), getattr(node, "attr", None)) for node in ast.walk(function)):
                callers.append((path.relative_to(root).as_posix(), function.name))
    assert callers == [("backup/services_access.py", "purge_expired_archives")]
