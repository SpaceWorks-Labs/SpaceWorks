"""A failed automatic power off tells staff once per stretch (decision 2395)."""

import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.devices import adapter_notifications
from apps.devices import services_adapter_off_alert as off_alert
from apps.devices import services_adapter_safety as safety
from apps.devices.models import AdapterBinding, AdapterCommand, AdapterEvent, AdapterStatus, Device
from apps.ed25519 import encode_key, fingerprint_public_key, generate_keypair
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db
Status = AdapterCommand.Status


@pytest.fixture
def binding():
    space = Makerspace.objects.create(name="Off lab", slug="off-lab")
    public = encode_key(generate_keypair()[1])
    device = Device.objects.create(makerspace=space, name="Bridge", kind="adapter", status="active", key_version=1,
                                   public_key=public, key_fingerprint=fingerprint_public_key(public))
    row = AdapterBinding.objects.create(makerspace=space, device=device, capabilities=["control"])
    AdapterStatus.objects.create(binding=row, makerspace=space, state="idle", payload={}, observed_at=timezone.now(),
                                 received_at=timezone.now())
    return AdapterBinding.objects.select_related("device", "status", "makerspace", "machine").get(pk=row.pk)


@pytest.fixture
def sent():
    with patch.object(adapter_notifications, "_send_off_failed") as send:
        yield send


def _off(binding, status, *, age=timedelta(minutes=11), **fields):
    now = timezone.now()
    return AdapterCommand.objects.create(
        makerspace_id=binding.makerspace_id, device=binding.device, binding=binding,
        device_key_version=binding.device.key_version, capability="control", command="power", params={"on": False},
        status=status, created_at=now - age, expires_at=now - age + timedelta(minutes=10), **fields)


@pytest.mark.parametrize("status", [Status.FAILED, Status.EXPIRED, Status.QUEUED, Status.LEASED])
def test_a_power_off_that_did_not_happen_is_told_once(binding, sent, status):
    _off(binding, status)
    assert off_alert.check_last_off(binding, timezone.now())
    _off(binding, status, age=timedelta(minutes=1) if status == Status.FAILED else timedelta(minutes=10, seconds=1))
    assert not off_alert.check_last_off(binding, timezone.now())
    assert sent.call_count == 1 and AdapterEvent.objects.count() == 1
    assert "may still be running" in sent.call_args.args[1]


def test_a_success_in_between_allows_a_second_notice(binding, sent):
    _off(binding, Status.FAILED, age=timedelta(minutes=30))
    assert off_alert.check_last_off(binding, timezone.now())
    _off(binding, Status.SUCCEEDED, age=timedelta(minutes=20), completed_at=timezone.now())
    assert not off_alert.check_last_off(binding, timezone.now())
    _off(binding, Status.FAILED)
    assert off_alert.check_last_off(binding, timezone.now())
    assert sent.call_count == 2


def test_nothing_while_it_is_still_on_its_way_or_in_a_paused_space(binding, sent):
    _off(binding, Status.QUEUED, age=timedelta(minutes=1))
    assert not off_alert.check_last_off(binding, timezone.now())
    _off(binding, Status.FAILED, age=timedelta(seconds=1))
    binding.makerspace.lifecycle_state = Makerspace.LifecycleState.SUSPENDED
    assert not off_alert.check_last_off(binding, timezone.now())
    assert not sent.called and not AdapterEvent.objects.exists()


def test_a_raising_power_off_step_tells_staff_and_stays_rolled_back(binding, sent):
    def broken():
        _off(binding, Status.QUEUED)
        raise RuntimeError("no queue")

    safety._safety_step(binding, "idle_power_off", broken)
    safety._safety_step(binding, "idle_power_off", broken)
    assert sent.call_count == 1 and not AdapterCommand.objects.exists()


@pytest.mark.parametrize("enabled", [True, False], ids=["on", "module-off"])
def test_the_sweep_tells_staff_only_while_adapters_are_on(binding, sent, monkeypatch, enabled):
    _off(binding, Status.FAILED)
    monkeypatch.setattr("apps.devices.adapter_access.adapters_enabled", lambda space_id, *_rest: enabled)
    safety.sweep_safety()
    assert sent.called is enabled


def test_an_adapter_cannot_take_the_notice_row_in_advance(binding, sent):
    _off(binding, Status.FAILED)
    for stretch in ("None:None", f"{binding.pk}"):
        AdapterEvent.objects.create(
            makerspace_id=binding.makerspace_id, device=binding.device, binding=binding, data={},
            operation_id=uuid.uuid5(uuid.NAMESPACE_URL, f"adapter-off-failed:{binding.pk}:{stretch}"),
            event_type="detection.reported", capability="detection", observed_at=timezone.now())
    assert off_alert.check_last_off(binding, timezone.now())
    assert sent.call_count == 1


def test_a_notice_that_could_not_be_sent_goes_out_on_a_later_pass(binding):
    _off(binding, Status.FAILED, age=timedelta(minutes=12))
    with patch.object(adapter_notifications, "_send", side_effect=RuntimeError("no outbox")):
        assert not off_alert.check_last_off(binding, timezone.now())
    assert not AdapterEvent.objects.exists()
    _off(binding, Status.QUEUED, age=timedelta(seconds=30))  # the retry does not hide the failure
    with patch.object(adapter_notifications, "_send", return_value=None) as send:
        assert off_alert.check_last_off(binding, timezone.now())
        assert not off_alert.check_last_off(binding, timezone.now())
    assert send.call_count == 1 and AdapterEvent.objects.count() == 1
