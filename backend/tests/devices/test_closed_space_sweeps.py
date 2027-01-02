"""One space that fails never stops a device sweep (no database needed)."""
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.devices import services_adapter_artifacts as artifacts
from apps.devices import services_adapter_history as history
from apps.devices import services_adapter_recording as recording
from apps.devices import services_adapter_retention as retention
from apps.devices import services_adapter_webhook as push
from apps.operations.cloud_jobs.contracts import GuardLost
from apps.operations.sweep_isolation import collect


@pytest.fixture(autouse=True)
def gate(monkeypatch):
    @contextmanager
    def admit(space_id, **_kwargs):
        yield True
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write", admit)


def _fails_for_the_first(done):
    def work(now, *, space_id):
        if space_id == 1:
            raise NotFound()
        done.append(space_id)
        return 1
    return work


def test_media_retention_goes_on_after_a_failing_space_and_step(monkeypatch):
    points, files = [], []
    monkeypatch.setattr(retention, "_spaces", lambda *querysets: [1, 2])
    monkeypatch.setattr(history, "sweep", _fails_for_the_first(points))
    monkeypatch.setattr(artifacts, "purge_expired", lambda now, *, space_id: files.append(space_id) or 1)
    with collect() as failures:
        counts = retention.sweep_media(timezone.now())
    assert (points, files) == ([2], [1, 2])
    assert counts == {"telemetry": 1, "artifacts": 2, "skipped": 0}
    assert failures.summary == "failed=1 job=devices.adapter_retention first_error=NotFound"


def test_recording_retention_goes_on_after_a_failing_space(monkeypatch):
    done = []
    monkeypatch.setattr(retention, "_spaces", lambda *querysets: [1, 2])
    monkeypatch.setattr("apps.devices.services_adapter_media.purge_recordings", _fails_for_the_first(done))
    with collect() as failures:
        assert retention.sweep_recordings(timezone.now()) == {"purged": 1, "skipped": 0}
    assert failures.count == 1
    assert done == [2]


def _rows(monkeypatch, *spaces):
    rows = MagicMock()
    rows.filter.return_value.values_list.return_value.distinct.return_value.order_by.return_value = spaces
    monkeypatch.setattr(push.AdapterWebhookDelivery, "objects", rows)


def test_the_push_sweep_goes_on_after_a_failing_space(monkeypatch):
    seen = []

    def enabled(space_id):
        seen.append(space_id)
        if space_id == 1:
            raise NotFound()
        return False
    _rows(monkeypatch, 1, 2)
    monkeypatch.setattr(push, "adapters_enabled", enabled)
    monkeypatch.setattr(push.audit, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr("apps.makerspaces.models.Makerspace.objects", MagicMock())
    push.sweep(timezone.now())
    assert seen == [1, 2]


@pytest.mark.parametrize("sweep", ["sweep_media", "sweep_recordings"])
def test_retention_stops_when_its_guard_is_lost(monkeypatch, sweep):
    def lost(now, *, space_id):
        raise GuardLost()
    monkeypatch.setattr(retention, "_spaces", lambda *querysets: [1, 2])
    monkeypatch.setattr(history, "sweep", lost)
    monkeypatch.setattr("apps.devices.services_adapter_media.purge_recordings", lost)
    with pytest.raises(GuardLost):
        getattr(retention, sweep)(timezone.now())


def test_a_safety_step_stops_at_its_time_limit_without_a_failure_record(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from apps.devices import services_adapter_safety as safety
    notes = []
    monkeypatch.setattr(safety, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(safety.audit, "record", lambda *args, **kwargs: notes.append(args[1]))
    binding = SimpleNamespace(pk=1, makerspace=None, device=None)

    def step(exc):
        raise exc
    with pytest.raises(SoftTimeLimitExceeded):
        safety._safety_step(binding, "idle", step, SoftTimeLimitExceeded())
    assert notes == []
    with collect() as failures:
        assert safety._safety_step(binding, "idle", step, ValueError()) is None
    assert (notes, failures.count) == (["devices.adapter_safety_failed"], 1)


def test_the_push_sweep_still_stops_at_its_time_limit(monkeypatch):
    def enabled(space_id):
        raise SoftTimeLimitExceeded()
    _rows(monkeypatch, 1, 2)
    monkeypatch.setattr(push, "adapters_enabled", enabled)
    with pytest.raises(SoftTimeLimitExceeded):
        push.sweep(timezone.now())


def test_each_retention_lock_admits_an_archived_space(monkeypatch):
    """The tenant lock of every step names the space as an archived clean-up."""
    from contextlib import nullcontext

    from apps.devices import services_adapter_cleanup as cleanup
    calls = []

    def lock(ids, **options):
        calls.append((set(ids), set(options["archived_cleanup"])))
        return []
    monkeypatch.setattr("apps.core.lock_order.lock_makerspace_rows", lock)
    monkeypatch.setattr(cleanup, "lock_makerspace_rows", lock)
    monkeypatch.setattr(recording, "lock_makerspace_rows", lock)
    monkeypatch.setattr(history.transaction, "atomic", nullcontext)
    points = MagicMock()
    points.filter.return_value.filter.return_value.order_by.return_value.values_list.return_value = [(7, 3)]
    monkeypatch.setattr(history.AdapterTelemetryPoint, "objects", points)
    history._roll(0, 60, timezone.now(), space_id=3)
    rows = MagicMock()
    rows.select_for_update.return_value.filter.return_value.first.return_value = None
    cleanup.record_delete_failure(rows, MagicMock(makerspace_id=3), field="x", action="y", id_field="z", now=None)
    monkeypatch.setattr(recording.storage_reservations, "object_operation", lambda *a, **k: nullcontext(True))
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", lambda key: None)
    due = MagicMock()
    due.return_value.filter.return_value.update.return_value = 0
    monkeypatch.setattr(recording, "due_recordings", due)
    recording._purge_recording(MagicMock(makerspace_id=3), timezone.now())
    assert calls == [({3}, {3})] * 3
