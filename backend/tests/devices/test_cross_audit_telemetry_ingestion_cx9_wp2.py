"""Real signed telemetry ingestion: quota loss, replay and independent history switch."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.devices.models import AdapterEvent, AdapterStatus, AdapterTelemetryDrop, AdapterTelemetryPoint
from apps.devices.services_adapter_history import sweep
from apps.payments.models import Payment
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
CAPS = ("status", "events", "telemetry", "telemetry.history", "sensor.report")
KEY = "machines.integrations.telemetry_history"


def payload(case, source, at, value=21):
    if source == "status":
        return "status", {"items": [{"binding_id": case["binding_id"], "state": "running",
            "observed_at": int(at.timestamp()), "telemetry": {"temperatures": {"bed": value}}}]}
    return "events", {"events": [{"binding_id": case["binding_id"], "operation_id": str(uuid4()),
        "type": "sensor.reading", "observed_at": int(at.timestamp()), "data": {"sensor": "room", "value": value}}]}


def send(case, request, result="stored"):
    response = case["sim"].post(*request)
    assert response_pair(response) == (200, None), response.data
    assert response.data["results"][0]["result"] == result
    return response


def points():
    return list(AdapterTelemetryPoint.objects.order_by("pk").values())


@pytest.mark.parametrize("source", ["status", "sensor"])
def test_signed_ingestion_zero_max_next_counts_loss_once_and_replay_never_recounts(source, monkeypatch, settings):
    settings.MANAGED_PLANS_ENABLED = False
    case = adapter_case("wp2-telemetry-quota", caps=CAPS)
    space = case["space"]
    now = timezone.now().replace(microsecond=0)
    clock = [now]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    space.resource_limit_overrides = {"adapter_telemetry_points": 0}
    space.save(update_fields=["resource_limit_overrides"])
    cache.clear()
    first = payload(case, source, now)
    send(case, first)
    assert points() == []
    assert AdapterTelemetryDrop.objects.get(makerspace=space).count == 1
    send(case, first, "stale" if source == "status" else "duplicate")
    assert AdapterTelemetryDrop.objects.get(makerspace=space).count == 1
    space.resource_limit_overrides = {"adapter_telemetry_points": 1}
    space.save(update_fields=["resource_limit_overrides"])
    clock[0] += timedelta(seconds=10)
    second = payload(case, source, clock[0], 22)
    send(case, second)
    row = AdapterTelemetryPoint.objects.get(makerspace=space)
    assert (row.series, row.avg, row.min, row.max, row.n, row.resolution) == (
        "temp.bed" if source == "status" else "sensor.room", 22, 22, 22, 1, 0)
    before = points()
    clock[0] += timedelta(seconds=10)
    third = payload(case, source, clock[0], 23)
    send(case, third)
    assert points() == before
    assert AdapterTelemetryDrop.objects.get(makerspace=space).count == 2
    send(case, third, "stale" if source == "status" else "duplicate")
    assert AdapterTelemetryDrop.objects.get(makerspace=space).count == 2
    assert AdapterTelemetryDrop.objects.filter(makerspace=space).count() == 1
    assert AdapterEvent.objects.filter(makerspace=space, event_type="sensor.reading").count() == (3 if source == "sensor" else 0)
    assert AdapterStatus.objects.filter(makerspace=space).count() == (1 if source == "status" else 0)
    assert Payment.objects.filter(makerspace=space).count() == 0


@pytest.mark.parametrize("source", ["status", "sensor"])
def test_history_off_keeps_ingestion_live_and_exact_retained_samples_restore(source, monkeypatch):
    case = adapter_case("wp2-telemetry-switch", caps=CAPS)
    space = case["space"]
    now = timezone.now().replace(microsecond=0)
    clock = [now]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    send(case, payload(case, source, now))
    before = points()
    features = list(space.enabled_features)
    space.enabled_features = [key for key in features if key != KEY]
    space.save(update_fields=["enabled_features"])
    cache.clear()
    clock[0] += timedelta(seconds=10)
    send(case, payload(case, source, clock[0]))
    assert points() == before
    assert AdapterTelemetryDrop.objects.filter(makerspace=space).count() == 0
    space.enabled_features = features
    space.save(update_fields=["enabled_features"])
    cache.clear()
    clock[0] += timedelta(seconds=10)
    send(case, payload(case, source, clock[0], 23))
    assert AdapterTelemetryPoint.objects.filter(makerspace=space).count() == 2
    assert list(AdapterTelemetryPoint.objects.filter(makerspace=space).order_by("ts").values_list("avg", flat=True)) == [21, 23]
    assert AdapterTelemetryPoint.objects.filter(pk=before[0]["id"]).values().get() == before[0]


def test_telemetry_retention_includes_exact_window_and_releases_only_older_samples():
    case = adapter_case("wp2-telemetry-retention", caps=CAPS)
    now = timezone.now().replace(microsecond=0)
    cutoff = now - timedelta(days=90)
    rows = [AdapterTelemetryPoint.objects.create(makerspace=case["space"], binding_id=case["binding_id"],
        series="sensor.room", resolution=900, ts=cutoff + timedelta(microseconds=offset), avg=21, min=21, max=21, n=1)
        for offset in (-1, 0, 1)]
    assert sweep(now=now, space_id=case["space"].pk) == 1
    assert list(AdapterTelemetryPoint.objects.order_by("ts").values_list("pk", flat=True)) == [rows[1].pk, rows[2].pk]
    assert sweep(now=now, space_id=case["space"].pk) == 0
    assert AdapterTelemetryPoint.objects.count() == 2
