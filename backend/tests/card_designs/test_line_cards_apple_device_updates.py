from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.card_designs.models import WalletPass
from apps.card_designs.wallet import devices, views_apple
from apps.constants import PRIVATE_NO_STORE
from tests.card_designs.flow_cd_world import rich_world


def test_apple_serial_watermark_and_cache_policy(monkeypatch):
    step = []
    rows = Mock()

    def serials(*args, **kwargs):
        assert step == ["watermark"]
        return ["serial"]

    def now():
        step.append("watermark")
        return datetime(2026, 1, 1, tzinfo=UTC)

    rows.filter.return_value = rows
    rows.values_list.side_effect = serials
    monkeypatch.setattr(views_apple, "WalletPass", SimpleNamespace(objects=Mock(filter=Mock(return_value=rows))))
    monkeypatch.setattr(views_apple, "timezone", SimpleNamespace(now=now))
    response = views_apple.ApplePassSerialsView().get(SimpleNamespace(query_params={}), "device", "pass.type")
    assert (response.status_code, response.data) == (200, {"serialNumbers": ["serial"], "lastUpdated": "1767225600"})
    assert response["Cache-Control"] == PRIVATE_NO_STORE


@pytest.mark.django_db
def test_apple_device_registration_reuses_the_pair():
    world = rich_world("apple-device-replay")
    row = WalletPass.objects.create(makerspace=world.space, member_card=world.mc, platform="apple",
                                    serial="apple-device-replay", pass_type_id="pass.test")
    assert devices.register_device(row, "device", "first") is True
    assert devices.register_device(row, "device", "replacement") is False
    assert list(row.devices.values_list("push_token", flat=True)) == ["replacement"]
