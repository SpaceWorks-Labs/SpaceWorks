"""D03 register_device: two new devices cannot both take the last free place on a pass."""
from contextlib import nullcontext
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import connection
from rest_framework.exceptions import ValidationError

from apps.card_designs.models import WalletDeviceRegistration, WalletPass
from apps.card_designs.wallet import devices
from apps.tenant_migration import gate_runtime
from tests.card_designs.flow_cd_world import rich_world


@pytest.mark.parametrize("others,known", [(19, False), (19, True), (20, False)])
def test_the_pass_row_is_locked_before_its_devices_are_counted(monkeypatch, others, known):
    steps = []
    passes, registrations = Mock(), Mock()
    passes.select_for_update.return_value.get.side_effect = lambda **_kw: steps.append("pass")
    registrations.filter.return_value.exclude.return_value.count.side_effect = lambda: steps.append("count") or others
    registrations.select_for_update.return_value.get_or_create.return_value = (
        SimpleNamespace(push_token="token", save=Mock()), not known)
    monkeypatch.setattr(devices, "WalletPass", SimpleNamespace(objects=passes), raising=False)
    monkeypatch.setattr(devices, "WalletDeviceRegistration", SimpleNamespace(objects=registrations))
    monkeypatch.setattr(devices, "lock_makerspaces", lambda *_a, **_kw: steps.append("space"))
    monkeypatch.setattr(devices, "_record", Mock())
    monkeypatch.setattr(gate_runtime, "tenant_write", lambda _space_id: nullcontext())
    row = SimpleNamespace(pk=1, makerspace_id=2)
    if others >= devices.MAX_DEVICES_PER_PASS:
        with pytest.raises(ValidationError):
            devices.register_device(row, "device", "token")
    else:
        assert devices.register_device(row, "device", "token") is (not known)
    assert steps == ["space", "pass", "count"]


@pytest.mark.django_db(transaction=True)
def test_two_new_devices_on_a_pass_with_one_free_place_register_one(monkeypatch):
    world = rich_world("wallet-device-cap")
    row = WalletPass.objects.create(makerspace=world.space, member_card=world.mc, platform="apple",
                                    serial="wallet-device-cap", pass_type_id="pass.test")
    for number in range(devices.MAX_DEVICES_PER_PASS - 1):
        devices.register_device(row, f"known-{number}", "token")
    inside, release, second_done, results = Event(), Event(), Event(), {}

    def pause(_row, _action, **_meta):
        if not inside.is_set():  # the first registration stays uncommitted, holding its locks
            inside.set()
            assert release.wait(10)

    monkeypatch.setattr(devices, "_record", pause)

    def register(name, done=None):
        try:
            results[name] = devices.register_device(row, name, "token")
        except Exception as exc:  # noqa: BLE001 - asserted below
            results[name] = exc
        finally:
            connection.close()
            if done is not None:
                done.set()

    first = Thread(target=register, args=("first",))
    second = Thread(target=register, args=("second", second_done))
    first.start()
    assert inside.wait(10)
    second.start()
    waited = not second_done.wait(1)
    release.set()
    first.join(10)
    second.join(10)
    assert waited, "the second registration counted beside the first"
    assert results["first"] is True and isinstance(results["second"], ValidationError)
    assert WalletDeviceRegistration.objects.filter(wallet_pass=row).count() == devices.MAX_DEVICES_PER_PASS
    assert devices.register_device(row, "first", "token") is False  # a known device still refreshes at the limit
