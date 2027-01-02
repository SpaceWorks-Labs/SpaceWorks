"""PostgreSQL: the sweep itself queues the owed power off again, once, over real rows (screens-02b-r6 F3 and F4)."""
from datetime import timedelta

import pytest

from apps.devices import services_adapter_safety as safety
from apps.devices.models import AdapterCommand, AdapterStatus, Device
from apps.machines.models import MachineSession
from tests.devices.route_world_cx11b_g3 import world

pytestmark = pytest.mark.django_db


def _lab(**config):
    w = world(False)
    # A session can only be open while sessions are switched on; ending one needs the switch.
    w.space.enabled_features = sorted({*w.space.enabled_features, "machines.sessions"})
    w.space.save(update_fields=["enabled_features"])
    w.binding.config = config
    w.binding.save(update_fields=["config"])
    AdapterStatus.objects.create(binding=w.binding, makerspace=w.space, state="idle", received_at=w.now, observed_at=w.now,
                                 payload={"power": "on"})
    w.session = MachineSession.objects.create(
        makerspace=w.space, machine=w.machine, machine_type=w.machine.machine_type, source="staff", member=w.member,
        started_at=w.now - timedelta(minutes=10))
    return w


def _offs(w):
    return AdapterCommand.objects.filter(binding=w.binding, capability="control", command="power", params__on=False)


def test_a_failed_power_off_is_queued_again_once():
    w = _lab(max_session_minutes=1)
    assert safety.sweep_safety(now=w.now)["session_ended"] == 1
    _offs(w).update(status="failed", attempts=1, completed_at=w.now)
    later = w.now + timedelta(minutes=11)
    assert safety.sweep_safety(now=later)["auto_off"] == 1
    assert safety.sweep_safety(now=later + timedelta(minutes=1))["auto_off"] == 0
    assert _offs(w).count() == 2
    _offs(w).update(status="succeeded", completed_at=later)
    assert safety.sweep_safety(now=later + timedelta(minutes=30))["auto_off"] == 0


def test_a_power_off_that_could_not_be_queued_is_found_again(monkeypatch):
    w = _lab(max_session_minutes=1)
    with monkeypatch.context() as broken:
        broken.setattr(safety, "queue_power_off", lambda *args, **kwargs: 1 / 0)
        safety.sweep_safety(now=w.now)
    assert not _offs(w).exists()
    assert safety.sweep_safety(now=w.now + timedelta(minutes=1))["auto_off"] == 1


def test_an_offline_bridge_gets_one_when_it_is_heard_again():
    w = _lab(max_session_minutes=1)
    Device.objects.filter(pk=w.device.pk).update(last_seen_at=w.now - timedelta(hours=1))
    safety.sweep_safety(now=w.now)
    later = w.now + timedelta(hours=2)
    assert safety.sweep_safety(now=later)["auto_off"] == 0
    Device.objects.filter(pk=w.device.pk).update(last_seen_at=later)
    assert safety.sweep_safety(now=later)["auto_off"] == 1
