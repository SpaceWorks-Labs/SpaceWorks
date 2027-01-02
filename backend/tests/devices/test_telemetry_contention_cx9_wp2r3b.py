"""All homogeneous/mixed signed telemetry creator pairs on DIFFERENT devices share one tenant slot."""
from itertools import combinations_with_replacement

import pytest
from django.core.cache import cache
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices.models import AdapterEvent, AdapterStatus, AdapterTelemetryDrop, AdapterTelemetryPoint, Device
from apps.managed_hosting.extra_quotas import extra_used
from apps.payments.models import Payment
from tests.devices.census_support_cx9_wp2r3b import signed
from tests.devices.helpers import create_device, enroll
from tests.devices.test_cross_audit_telemetry_ingestion_cx9_wp2 import CAPS, payload
from tests.devices.test_quota_writers_cx9_wp2r3b import CASES, OPERATIONS
from tests.limits_0120.concurrency_helpers_cx7 import race_posts
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.parity_0120.adapter_api.adapter_case import SimAdapter, adapter_case

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices]
KEY = "adapter_telemetry_points"
PAIRS = tuple(combinations_with_replacement(sorted(OPERATIONS[KEY]), 2))


class Poster:
    def __init__(self, case, operation):
        self.case, self.operation = case, operation

    def post(self, _url, body, **_kwargs):
        return signed(self.case, self.operation, body)


@pytest.mark.parametrize("left,right", PAIRS)
def test_every_signed_writer_pair_records_one_sample_and_one_visible_drop(left, right, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    assert OPERATIONS[KEY] == set(CASES[KEY])
    first = adapter_case("r3b-telemetry-race", caps=CAPS)
    created = create_device(first["client"], first["space"], kind="adapter", name="Second sensor")
    response, private, _ = enroll(created["enrollment"])
    assert response_pair(response) == (200, None)
    device = Device.objects.get(pk=created["device"]["id"])
    sim = SimAdapter(device, private)
    assert response_pair(sim.hello(CAPS)) == (200, None)
    bound = first["client"].post(reverse("devices:admin-adapter-binding-create", args=[device.pk]), {
        "target_type": "machine", "machine_id": first["machine"].pk, "capabilities": list(CAPS[1:])}, format="json")
    assert response_pair(bound) == (201, None)
    second = {**first, "device": device, "sim": sim, "binding_id": bound.data["id"]}
    first["space"].resource_limit_overrides = {KEY: 1}
    first["space"].save(update_fields=["resource_limit_overrides"])
    cache.clear()
    audits = list(AuditLog.objects.values_list("pk", flat=True))
    now = timezone.now()
    bodies = [payload(case, CASES[KEY][operation], now, value)[1]
              for case, operation, value in ((first, left, 21), (second, right, 22))]
    result = race_posts([Poster(first, left), Poster(second, right)], "", bodies)
    assert [(status, body.get("code")) for status, body in result] == [(200, None), (200, None)]
    assert [body["results"][0]["result"] for _, body in result] == ["stored", "stored"]
    assert AdapterTelemetryPoint.objects.count() == extra_used(first["space"], KEY) == 1
    assert list(AdapterTelemetryDrop.objects.values_list("makerspace_id", "count")) == [(first["space"].pk, 1)]
    sources = [CASES[KEY][op] for op in (left, right)]
    assert AdapterStatus.objects.count() == sources.count("status")
    assert AdapterEvent.objects.filter(event_type="sensor.reading").count() == sources.count("sensor")
    assert list(AuditLog.objects.values_list("pk", flat=True)) == audits
    assert Payment.objects.count() == 0
