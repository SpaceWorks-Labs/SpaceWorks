"""unit-scope-wider-3 S3 and S4 (decision 2296): scanned text and adapter keys stay out of a limited manager's reach.

An adapter runs machines every unit uses. Whoever completes a key rotation holds its identity: they lease the
jobs of every unit and the real adapter stops working.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.devices import services_enrollment as keys
from apps.devices.models import AdapterEvent, Device
from apps.devices.serializers_adapter import EventSerializer
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.devices.helpers import enroll
from tests.fixed_roles.helpers import staff_account
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units

DEVICES = rbac.Action.MANAGE_DEVICES


@pytest.mark.parametrize("kind,status,bound,shared", [
    ("adapter", "active", False, True), ("adapter", "revoked", False, True), ("adapter", "pending", True, True),
    ("adapter", "pending", False, False), ("label_printer", "active", False, False),
])
def test_only_a_new_unbound_adapter_may_get_a_key_from_a_limited_manager(kind, status, bound, shared, limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(keys.AdapterBinding, "objects", NS(filter=lambda **_k: NS(exists=lambda: bound)))
    device = Device(kind=kind, status=status, makerspace_id=SPACE.pk)
    assert keys.serves_every_unit(device) is shared
    keys._require_key_authority(ACTOR, device)
    limits.narrow = {DEVICES}
    if shared:
        assert refused(keys._require_key_authority, ACTOR, device)
    else:
        keys._require_key_authority(ACTOR, device)


def test_scanned_text_is_left_out_and_the_stored_event_is_untouched():
    event = AdapterEvent(event_type="scan.reported", capability="scan.report",
                         data={"code_type": "nfc", "value": "CARD-1"}, observed_at=timezone.now())
    assert EventSerializer(event).data["data"] == {"code_type": "nfc", "value": "CARD-1"}
    assert EventSerializer(event, context={"hide_scanned_text": True}).data["data"] == {"code_type": "nfc"}
    assert event.data["value"] == "CARD-1"
    other = AdapterEvent(event_type="sensor.reported", capability="sensor.report", data={"value": 4},
                         observed_at=timezone.now())
    assert EventSerializer(other, context={"hide_scanned_text": True}).data["data"] == {"value": 4}


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_neither_starts_nor_completes_a_rotation_and_reads_no_scanned_text():
    case = adapter_case("wider3-keys")
    space, device, boss = case["space"], case["device"], case["client"]
    user = staff_account(space, "wider3-keys-lead")
    lead = authenticated_client(user)
    start = reverse("devices:admin-device-enrollment-create", args=[device.pk])
    opened = lead.post(start, {}, format="json")  # before the limit: allowed
    assert opened.status_code == 201, opened.data
    confine(space, user, units(space)[0])

    assert refused_response(lead.post(start, {}, format="json"))
    before = Device.objects.get(pk=device.pk)
    answer = _complete(opened.data)
    device.refresh_from_db()
    assert answer.status_code >= 400
    assert (device.key_version, device.key_fingerprint) == (before.key_version, before.key_fingerprint)

    AdapterEvent.objects.create(makerspace=space, device=device, binding_id=case["binding_id"], operation_id=uuid4(),
        event_type="scan.reported", capability="scan.report", data={"code_type": "nfc", "value": "CARD-1"},
        observed_at=timezone.now() - timedelta(minutes=1))
    events = reverse("devices:admin-adapter-events", args=[device.pk])
    assert "CARD-1" not in str(lead.get(events).json()) and "CARD-1" in str(boss.get(events).json())

    fresh = boss.post(start, {}, format="json")
    assert fresh.status_code == 201 and _complete(fresh.data).status_code == 200
    device.refresh_from_db()
    assert device.key_version == before.key_version + 1


def _complete(grant):
    return enroll(grant)[0]
