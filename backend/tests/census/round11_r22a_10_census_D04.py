"""Round 22A shard 10 (decisions 627, 760, 898): adapter access cache, artifact retention, watch snapshots and status throttling.

Adapter windows are ELAPSED durations (the cache lifetime, N retention days from the capture clock, an open watch, a 5 s status interval), never a tenant day, so each proof is the exact microsecond rule against a
real enrolled adapter (``tests.parity_0120.adapter_api.adapter_case``) in a New York space.

* ``services_adapter_offline.build``       ``issued_at`` is the clock (whole epoch seconds) and the cache expires ``ttl_seconds(binding)`` later
* ``services_adapter_artifacts._new_upload``  an artifact row expires ``retention_days(kind)`` elapsed days after the capture clock
* ``services_adapter_watch.request_snapshot``  a snapshot may be requested while the watch ``expires_at > now`` (strict)
* ``services_adapter_status.store_status``  a status within ``MIN_INTERVAL_SECONDS`` of the last is ``throttled`` (strict: exactly the interval later is stored)
"""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import adapter_world, EDGE, freeze
from tests.census.scenarios_census_D04 import key

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _k(module, name):
    return key(module, name)


def epoch(at):
    return (at - EPOCH) // timedelta(seconds=1)


_adapter = adapter_world


def offline_build(invoke, case, patch):
    from apps.devices.services_adapter_offline import ttl_seconds
    from apps.devices.models import AdapterBinding
    world = _adapter(caps=("status", "access.cache"))
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        reply = invoke(world["principal"], world["binding_id"])
        assert reply["issued_at"] == epoch(at), (case.name, at)  # floored epoch seconds
        assert reply["expires_at"] == reply["issued_at"] + ttl_seconds(binding), (case.name, at)  # an elapsed lifetime


def new_upload(invoke, case, patch):
    from apps.devices.models import AdapterArtifact, AdapterBinding
    from apps.devices.services_adapter_artifacts import retention_days
    world = _adapter()
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        body = {"kind": "thumbnail", "content_type": "image/jpeg", "size_bytes": 123, "operation_id": str(uuid4())}
        invoke(world["device"], binding, body, at)
        row = AdapterArtifact.objects.get(operation_id=body["operation_id"])
        assert (row.captured_at, row.expires_at) == (at, at + timedelta(days=retention_days("thumbnail"))), (case.name, at)  # elapsed days


def request_snapshot(invoke, case, patch):
    from apps.devices.services_adapter_core import AdapterError
    from apps.devices.models import AdapterBinding, AdapterCommand, AdapterWatch
    world = _adapter(caps=("status", "media.stream", "media.snapshot"))
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    end = case.bounds[1]
    watch = AdapterWatch.objects.create(makerspace=world["space"], binding=binding, viewer=world["manager"], expires_at=end)
    for at, open_ in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if open_:
            assert invoke(world["manager"], watch.pk).command == "snapshot", (case.name, at)
        else:
            with pytest.raises(AdapterError):
                invoke(world["manager"], watch.pk)  # strict: AT expires_at the watch has ended
    assert AdapterCommand.objects.filter(binding=binding, command="snapshot").count() == 1, case.name


def store_status(invoke, case, patch):
    from apps.devices.services_adapter_status import MIN_INTERVAL_SECONDS
    world = _adapter()
    end = case.bounds[1]
    gap = timedelta(seconds=MIN_INTERVAL_SECONDS)

    def report(observed, at):
        freeze(patch, at)
        body = {"items": [{"binding_id": world["binding_id"], "observed_at": observed, "state": "idle"}]}
        return invoke(world["principal"], body)["results"][0]["result"]
    assert report(epoch(end), end) == "stored", case.name
    assert report(epoch(end) + 1, end + gap - EDGE) == "throttled", case.name
    assert report(epoch(end) + 1, end + gap) == "stored", case.name  # strict: exactly the interval later is stored


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("devices.services_adapter_offline", "build", offline_build),
    _case("devices.services_adapter_artifacts", "_new_upload", new_upload),
    _case("devices.services_adapter_watch", "request_snapshot", request_snapshot),
    _case("devices.services_adapter_status", "store_status", store_status),
))
DATABASE_CASES = set(CASES)
