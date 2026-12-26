"""A running self-host export is judged by its heartbeat, not by the age of the click (review G3-8)."""
import time
import uuid

from django.utils import timezone

from apps.tenant_migration import selfhost_move_heartbeat as heartbeat
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest


def test_the_sweep_reads_the_heartbeat_and_the_queue_wait():
    query = SelfHostMoveRequest.objects.filter(heartbeat.interrupted(timezone.now(), 7200)).query
    where = str(query).split(" WHERE ", 1)[1]
    assert '"heartbeat_at" >= ("tenant_migration_selfhostmoverequest"."updated_at")' in where
    assert '"heartbeat_at" <=' in where and '"heartbeat_at" IS NULL' in where and '"updated_at" <=' in where
    assert heartbeat.SILENT_SECONDS >= 3 * heartbeat.BEAT_SECONDS


def test_the_worker_beats_at_once_then_on_a_thread_and_stops(monkeypatch):
    beats = []
    monkeypatch.setattr(heartbeat, "BEAT_SECONDS", 0.01)
    monkeypatch.setattr(heartbeat, "beat", lambda move_id, attempt: beats.append(attempt) or True)
    attempt = uuid.uuid4()
    with heartbeat.exporting_heartbeat(uuid.uuid4(), attempt):
        assert beats == [attempt]
        deadline = time.monotonic() + 5
        while len(beats) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
    seen = len(beats)
    assert seen >= 3
    time.sleep(0.05)
    assert len(beats) == seen


def test_a_failed_beat_does_not_stop_the_export(monkeypatch):
    def broken(move_id, attempt):
        raise RuntimeError("database away")

    monkeypatch.setattr(heartbeat, "beat", broken)
    with heartbeat.exporting_heartbeat(uuid.uuid4(), uuid.uuid4()):
        pass
