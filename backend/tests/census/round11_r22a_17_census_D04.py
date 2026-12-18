"""Round 22A shard 17 (decisions 627, 760, 898): signed device request skew.

* ``devices.authentication.DeviceAuthentication.authenticate``  a signed request is accepted while ``abs(now_seconds - timestamp) <= DEVICE_SIGNATURE_MAX_SKEW_SECONDS`` (strict ``>`` refuses): ELAPSED
  whole seconds on the device protocol clock (``time.time``, patched here to the scenario instant), never a tenant day; both the past and the future side are probed
"""
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import key


def authenticate(invoke, case, patch):
    from rest_framework.exceptions import AuthenticationFailed
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory
    from apps.devices import authentication
    from apps.devices.authentication import DeviceAuthentication
    from tests.devices.helpers import HEARTBEAT, active_device, signed_headers
    _, _, _, device_id, private = active_device("r22a-" + uuid4().hex[:10])
    from apps.devices.models import Device
    device = Device.objects.get(pk=device_id)
    now = int(case.bounds[1].timestamp())
    patch.setattr(authentication, "time", NS(time=lambda: float(now)))
    skew = settings.DEVICE_SIGNATURE_MAX_SKEW_SECONDS
    for offset, accepted in ((-skew, True), (skew, True), (-skew - 1, False), (skew + 1, False)):
        headers = signed_headers(device.pk, device.key_version, private, target=HEARTBEAT, timestamp=now + offset)
        request = Request(APIRequestFactory().post(HEARTBEAT, data=b"", content_type="application/json", **headers))
        if accepted:
            principal, _ = invoke(DeviceAuthentication(), request)
            assert principal.device_id == device.pk, (case.name, offset)
        else:
            with pytest.raises(AuthenticationFailed):
                invoke(DeviceAuthentication(), request)  # strict: one second past the skew is refused


_K = key("devices.authentication", "DeviceAuthentication.authenticate")
CASES = {_K: callable_case(_K, authenticate)}
DATABASE_CASES = {_K}
