"""GAP-MACH3 (decisions 1150/1169): closed states of the adapter binding, webhook and device admin routes.

An unbound binding answers every route with the identical 404 a missing id gets (no oracle) and creates nothing;
disabling a webhook and revoking a device are idempotent with one audit/event row; a revoked device stays
editable as a record but is never re-armed. Live effects: `test_admin_routes_a/b_cx11b_g3.py`,
`test_pointer_watch_routes_cx11b_g3.py` and `test_enrollment.py`.
"""
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.devices.models import AdapterCommand, AdapterWatch, AdapterWebhook, Device, DeviceEvent
from tests.devices.helpers import HEARTBEAT, active_device, heartbeat, signed_headers
from tests.devices.route_world_cx11b_g3 import hook, world
from tests.maintenance.route_support_cx11b_g3 import send
from tests.modules.switch_matrix_object_helpers import response_pair
from django.urls import reverse

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_machines]

BINDING_CALLS = [
    ("admin-adapter-binding-config", "put", {"auto_off_idle_minutes": 17, "require_area_clear": True}),
    ("admin-adapter-binding-command", "post", {"capability": "control", "command": "pause", "params": {}}),
    ("admin-adapter-watch-create", "post", {"reason": "Retained inspection", "record": False}),
    ("admin-adapter-log-bundle", "post", {}),
    ("admin-adapter-binding-detail", "delete", {}),
]


def test_every_route_on_an_unbound_binding_is_the_same_404_as_a_missing_id_and_creates_nothing():
    w = world(False)
    gone = w.binding.pk
    assert send(w.client, "devices:admin-adapter-binding-detail", [gone], "delete").status_code == 204
    before = (AdapterCommand.objects.count(), AdapterWatch.objects.count())
    for name, method, body in BINDING_CALLS:
        closed = send(w.client, "devices:" + name, [gone], method, body)
        missing = send(w.client, "devices:" + name, [uuid4()], method, body)
        assert response_pair(closed) == (404, "not_found") == response_pair(missing), name
    assert (AdapterCommand.objects.count(), AdapterWatch.objects.count()) == before


def test_disabling_a_webhook_twice_is_idempotent_with_one_audit_row_and_keeps_the_endpoint():
    w = world(False)
    row = hook(w)
    for _ in range(2):
        assert send(w.client, "devices:admin-adapter-webhook", [w.device.pk], "delete").status_code == 204
    row = AdapterWebhook.objects.get(pk=row.pk)
    assert (row.enabled, row.disabled_reason, row.url) == (False, "staff", "https://hooks.example.test/old")
    assert AuditLog.objects.filter(makerspace=w.space, action="devices.adapter_webhook_disabled").count() == 1


def _revoked():
    space, _manager, client, device_id, private_key = active_device("gmach3-dev-revoked")
    first = client.post(reverse("devices:admin-device-revoke", args=[device_id]))
    assert first.status_code == 200 and first.data["status"] == "revoked"
    return space, client, device_id, private_key


def test_revoking_a_revoked_device_is_an_idempotent_200_with_one_event_and_the_same_revoked_at():
    _space, client, device_id, _key = _revoked()
    stamp = Device.objects.get(pk=device_id).revoked_at
    again = client.post(reverse("devices:admin-device-revoke", args=[device_id]))
    assert again.status_code == 200 and again.data["status"] == "revoked"
    assert Device.objects.get(pk=device_id).revoked_at == stamp
    assert DeviceEvent.objects.filter(device_id=device_id, event_type="revoked").count() == 1


def test_a_revoked_device_stays_editable_as_a_record_but_its_signature_is_never_re_armed():
    _space, client, device_id, private_key = _revoked()
    renamed = client.patch(reverse("devices:admin-device-detail", args=[device_id]), {"name": "Retired printer"},
                           format="json")
    assert renamed.status_code == 200 and renamed.data["status"] == "revoked"
    device = Device.objects.get(pk=device_id)
    assert (device.name, device.status) == ("Retired printer", "revoked")
    response = heartbeat(signed_headers(device_id, device.key_version, private_key, target=HEARTBEAT))
    assert response_pair(response) == (401, "authentication_failed")
