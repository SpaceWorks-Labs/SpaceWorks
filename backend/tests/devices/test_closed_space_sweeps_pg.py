"""Retention and push sweeps with an archived space beside a working one."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.db import DatabaseError
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices import services_adapter_history as history
from apps.devices import services_adapter_retention as retention
from apps.devices import services_adapter_webhook as push
from apps.devices.models import (
    AdapterArtifact, AdapterBinding, AdapterTelemetryPoint, AdapterWebhook, AdapterWebhookDelivery,
)
from apps.makerspaces.models import Makerspace
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def two():
    """An archived space (the lower id, so swept first) and a working one."""
    closed, live = adapter_case("sweep-closed"), adapter_case("sweep-live")
    assert closed["space"].pk < live["space"].pk
    Makerspace.objects.filter(pk=closed["space"].pk).update(archived_at=timezone.now())
    return closed, live


def _point(case, age, resolution=history.RAW):
    return AdapterTelemetryPoint.objects.create(
        makerspace=case["space"], binding_id=case["binding_id"], series="temp.bed", resolution=resolution,
        ts=timezone.now() - age, avg=20, min=20, max=20, n=1)


def _artifact(case):
    return AdapterArtifact.objects.create(
        makerspace=case["space"], binding_id=case["binding_id"], operation_id=uuid4(), kind="snapshot",
        content_type="image/jpeg", object_key=f"adapter-artifacts/{case['space'].pk}/{uuid4()}", size_bytes=10,
        status="ready", expires_at=timezone.now() - timedelta(days=1))


def test_an_archived_space_expires_its_data_and_the_next_space_is_swept(two, monkeypatch):
    deleted = []
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", deleted.append)
    closed, live = two
    raw = _point(closed, timedelta(days=2))
    old = _point(closed, timedelta(days=200), history.QUARTER)
    mine, theirs = _artifact(closed), _artifact(live)
    counts = retention.sweep_media()
    assert counts == {"telemetry": 2, "artifacts": 2, "skipped": 0}
    assert not AdapterTelemetryPoint.objects.filter(pk__in=(raw.pk, old.pk)).exists()
    assert AdapterTelemetryPoint.objects.get(makerspace=closed["space"]).resolution == history.MINUTE
    assert set(deleted) == {mine.object_key, theirs.object_key}


def test_a_refused_deletion_in_an_archived_space_is_noted_and_the_next_space_is_swept(two, monkeypatch):
    closed, live = two
    mine, theirs = _artifact(closed), _artifact(live)

    def purge(key):
        if key == mine.object_key:
            raise OSError("storage down")
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", purge)
    assert retention.sweep_media()["artifacts"] == 1
    mine.refresh_from_db()
    theirs.refresh_from_db()
    assert mine.purge_attempted_at is not None and theirs.status == "purged"
    assert AuditLog.objects.filter(makerspace=closed["space"],
                                   action="devices.adapter_artifact_purge_failed").count() == 1


def _delivery(case):
    device = case["device"]
    AdapterWebhook.objects.create(device=device, makerspace=case["space"], url="https://hooks.example.com/x")
    return AdapterWebhookDelivery.objects.create(
        makerspace=case["space"], device=device, event_type="ping", envelope={"id": str(uuid4())},
        next_attempt_at=timezone.now() - timedelta(minutes=1))


def test_a_push_of_an_archived_space_ends_and_the_next_space_is_sent(two, monkeypatch):
    monkeypatch.setattr("apps.outbound_policy.is_public_https", lambda url, ports=None: True)
    sent = []
    monkeypatch.setattr(push, "_post", lambda url, body, headers: sent.append(headers["X-SpaceWorks-Delivery"]) or 200)
    closed, live = two
    mine, theirs = _delivery(closed), _delivery(live)
    result = push.sweep()
    mine.refresh_from_db()
    theirs.refresh_from_db()
    assert (mine.status, mine.last_error, mine.attempts) == ("dead", "space_closed", 0)
    assert theirs.status == "delivered" and sent == [str(theirs.pk)]
    assert (result["attempted"], result["delivered"]) == (2, 1)


def test_one_failing_delivery_leaves_the_others_going(two, monkeypatch):
    live = two[1]
    first = _delivery(live)
    second = AdapterWebhookDelivery.objects.create(
        makerspace=live["space"], device=live["device"], event_type="ping", envelope={}, next_attempt_at=timezone.now())
    tried = []

    def deliver(pk, now=None):
        tried.append(pk)
        if pk == first.pk:
            raise DatabaseError("busy")
        return "delivered"
    monkeypatch.setattr(push, "deliver", deliver)
    assert push.sweep()["delivered"] == 1
    assert tried == [first.pk, second.pk]


def test_the_safety_sweep_leaves_an_archived_space_alone(two, monkeypatch):
    from apps.devices import services_adapter_safety as safety
    from apps.devices.models import AdapterStatus
    for case in two:
        binding = AdapterBinding.objects.get(pk=case["binding_id"])
        AdapterStatus.objects.get_or_create(binding=binding, defaults={
            "makerspace": case["space"], "state": "idle", "observed_at": timezone.now(), "received_at": timezone.now()})
    seen = []
    monkeypatch.setattr(safety, "_sweep_binding", lambda binding, *args, **kwargs: seen.append(binding.makerspace_id))
    safety.sweep_safety()
    assert seen == [two[1]["space"].pk]
