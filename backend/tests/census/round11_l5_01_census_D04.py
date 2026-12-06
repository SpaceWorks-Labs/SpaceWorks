"""Round 11 lane 5 (decision 1273, commit 4dafea706): the locked-space device enrollment admission reads a stored instant.

``tenant_migration.locked_device.admits_locked_enrollment(view, targets)`` admits an enrollment request into a locked space only while
the real ``DeviceEnrollment.is_open(now)`` rule holds (``expires_at > now``, strict, and neither used nor revoked), the presented token
matches the stored digest, and exactly the enrollment's own makerspace is targeted. The proof stamps a real enrollment's ``expires_at``
to the scenario boundary and asks the admission at ``end - 1us`` (admitted), ``end`` and ``end + 1us`` (refused). The token, target and
used/revoked rules are the independent effect oracle, so an early ``False`` can never pass the boundary rows.
"""
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

_KEY = key("tenant_migration.locked_device", "admits_locked_enrollment")


def _view(enrollment_id, token, url_name="device-enrollment-challenge"):
    body = {"token": token, "public_key": "A" * 43}
    return NS(request=NS(resolver_match=NS(url_name=url_name), data=body), kwargs={"pk": enrollment_id})


def admitted_while_open(invoke, case, patch):
    from uuid import uuid4

    from apps.devices.models import DeviceEnrollment
    from tests.devices.helpers import create_device, device_space, staff_client

    slug = "l5d04-" + uuid4().hex[:10]
    space = device_space(slug)
    _, client = staff_client(space, slug + "-manager")
    created = create_device(client, space)["enrollment"]
    enrollment_id, token = created["enrollment_id"], created["token"]
    end = case.bounds[1]
    stamp(DeviceEnrollment.objects.get(pk=enrollment_id), expires_at=end)
    for at, open_ in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        assert invoke(_view(enrollment_id, token), (space.pk,)) is open_, (case.name, at)  # strict: AT expires_at it is closed
    freeze(patch, end - EDGE)
    assert invoke(_view(enrollment_id, token), (space.pk,)) is True
    assert invoke(_view(enrollment_id, "x" * 20), (space.pk,)) is False  # wrong token
    assert invoke(_view(enrollment_id, token), (space.pk + 1,)) is False  # another makerspace's target
    assert invoke(_view(enrollment_id, token), (space.pk, space.pk + 1)) is False  # more than one target
    stamp(DeviceEnrollment.objects.get(pk=enrollment_id), revoked_at=end - EDGE)
    assert invoke(_view(enrollment_id, token), (space.pk,)) is False  # a revoked grant is never admitted


CASES = {_KEY: callable_case(_KEY, admitted_while_open)}
DATABASE_CASES = {_KEY}
