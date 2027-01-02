"""Real telemetry writers, batch admission, fail-safe history and retention counter conservation."""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices import services_adapter_history as history
from apps.devices.adapters.registry import CAPABILITIES
from apps.devices.models import AdapterBinding, AdapterTelemetryDrop, AdapterTelemetryPoint
from apps.managed_hosting.extra_quotas import extra_used
from apps.payments.models import Payment
from tests.devices.census_support_cx9_wp2r3b import signed, target
from tests.devices.test_cross_audit_telemetry_ingestion_cx9_wp2 import CAPS, payload, points
from tests.devices.test_quota_writers_cx9_wp2r3b import CASES, OPERATIONS
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
KEY = "adapter_telemetry_points"


@pytest.mark.parametrize("operation", sorted(OPERATIONS[KEY]))
def test_each_real_ingestion_writer_is_fail_safe_when_history_cannot_write(operation, monkeypatch, caplog):
    assert OPERATIONS[KEY] == set(CASES[KEY])
    case = adapter_case("r3b-history-failure", caps=CAPS)
    source = CASES[KEY][operation]
    _, body = payload(case, source, timezone.now())
    before_audit = list(AuditLog.objects.values_list("pk", flat=True))
    def unavailable(*args, **kwargs):
        raise RuntimeError("simulated history insert outage")
    monkeypatch.setattr(AdapterTelemetryPoint.objects, "bulk_create", unavailable)
    response = signed(case, operation, body, url=target(operation))
    assert response_pair(response) == (200, None)
    assert response.data["results"][0]["result"] == "stored"
    assert points() == []
    assert AdapterTelemetryDrop.objects.count() == 0
    assert list(AuditLog.objects.values_list("pk", flat=True)) == before_audit
    assert Payment.objects.count() == 0
    assert [record.getMessage() for record in caplog.records if record.name == history.__name__] == [
        "adapter telemetry history failed" if source == "status" else "adapter sensor history failed"]


@pytest.mark.parametrize("headroom", [0, -1, 1])
def test_status_batch_is_admitted_whole_or_dropped_whole_at_the_real_series_bound(headroom):
    case = adapter_case("r3b-series-bound", caps=CAPS)
    count = history.MAX_SERIES_PER_REPORT
    case["space"].resource_limit_overrides = {KEY: count + headroom}
    case["space"].save(update_fields=["resource_limit_overrides"])
    cache.clear()
    operation = next(op for op in OPERATIONS[KEY] if CASES[KEY][op] == "status")
    body = {"items": [{"binding_id": case["binding_id"], "state": "running",
        "observed_at": int(timezone.now().timestamp()), "telemetry": {
            "temperatures": {"s" + str(index): index for index in range(count + 1)}}}]}
    response = signed(case, operation, body)
    assert response_pair(response) == (200, None)
    assert response.data["results"][0]["result"] == "stored"
    admitted = count if headroom >= 0 else 0
    assert extra_used(case["space"], KEY) == admitted
    assert list(AdapterTelemetryPoint.objects.order_by("id").values_list("series", "avg")) == (
        [("temp.s" + str(index), index) for index in range(count)] if admitted else [])
    assert list(AdapterTelemetryDrop.objects.values_list("count", flat=True)) == ([] if admitted else [count])
    assert Payment.objects.count() == 0


def test_numeric_status_boundaries_come_from_the_capability_schema_and_refuse_the_next_value():
    case = adapter_case("r3b-numeric-bound", caps=CAPS)
    schema = CAPABILITIES["telemetry"].status_props["telemetry"]["properties"]["temperatures"]["additionalProperties"]
    operation = next(op for op in OPERATIONS[KEY] if CASES[KEY][op] == "status")
    now = timezone.now()
    for value in (schema["minimum"] - 1, schema["maximum"] + 1, True):
        _, body = payload(case, "status", now, value)
        response = signed(case, operation, body)
        assert response_pair(response) == (400, "invalid_payload")
        assert points() == []
    _, body = payload(case, "status", now)
    body["items"][0]["telemetry"]["temperatures"] = {"low": schema["minimum"], "high": schema["maximum"]}
    response = signed(case, operation, body)
    assert response_pair(response) == (200, None)
    assert list(AdapterTelemetryPoint.objects.order_by("series").values_list("series", "avg")) == [
        ("temp.high", schema["maximum"]), ("temp.low", schema["minimum"])]
    assert AdapterTelemetryDrop.objects.count() == 0


def test_rollup_releases_capacity_conserves_weighted_samples_and_ignores_new_admission_limit(settings):
    settings.ADAPTER_TELEMETRY_RAW_HOURS = 24
    settings.ADAPTER_TELEMETRY_MINUTE_DAYS = 7
    case = adapter_case("r3b-history-rollup", caps=CAPS)
    binding = AdapterBinding.objects.get(pk=case["binding_id"])
    now = timezone.now()
    start = (now - timedelta(hours=25)).replace(second=0, microsecond=0)
    for seconds, value, weight in ((1, 2, 1), (2, 6, 3)):
        AdapterTelemetryPoint.objects.create(makerspace=case["space"], binding=binding, series="temp.bed",
            ts=start + timedelta(seconds=seconds), avg=value, min=value, max=value, n=weight)
    assert extra_used(case["space"], KEY) == 2
    case["space"].resource_limit_overrides = {KEY: 0}
    case["space"].save(update_fields=["resource_limit_overrides"])
    cache.clear()
    audits = list(AuditLog.objects.values_list("pk", flat=True))
    assert history.sweep(now=now, space_id=case["space"].pk) == 2
    assert extra_used(case["space"], KEY) == 1
    assert list(AdapterTelemetryPoint.objects.values_list("resolution", "ts", "avg", "min", "max", "n")) == [
        (60, start, 5, 2, 6, 4)]
    before = points()
    assert history.sweep(now=now, space_id=case["space"].pk) == 0
    assert points() == before
    assert list(AuditLog.objects.values_list("pk", flat=True)) == audits
    assert AdapterTelemetryDrop.objects.count() == 0
