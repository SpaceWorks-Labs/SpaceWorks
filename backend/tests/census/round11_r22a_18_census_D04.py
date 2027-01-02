"""Round 22A shard 18 (decisions 627, 760, 898): adapter artifact links, artifact completion and recording retention.

Adapter windows are ELAPSED durations or stored instants (a watch ``expires_at``, a pending artifact ``expires_at``, 7 retention days), never a tenant day, so each proof is the exact microsecond rule against a
real enrolled adapter in a New York space.

* ``services_adapter_artifacts._validate_links``  an audio recording is only allowed while an acknowledged recording watch has ``expires_at > now`` (strict)
* ``services_adapter_artifacts._completion_row``  a pending artifact completes while ``expires_at > now`` (strict); AT the instant it is expired (410)
* ``services_adapter_recording.recording_upload`` a stored recording expires ``RECORDING_DAYS`` elapsed days after the clock
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r22a_world_census_D04 import adapter_world, EDGE, freeze
from tests.census.scenarios_census_D04 import key


_adapter = adapter_world


def validate_links(invoke, case, patch):
    from apps.devices.models import AdapterBinding, AdapterWatch
    from apps.devices.services_adapter_core import AdapterError
    world = _adapter()
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    end = case.bounds[1]
    AdapterWatch.objects.create(makerspace=world["space"], binding=binding, viewer=world["manager"], record=True, audio=True, audio_notice_ack=True, expires_at=end)
    for at, allowed in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if allowed:
            invoke(world["device"], binding, {"kind": "audio_recording"})
        else:
            with pytest.raises(AdapterError):
                invoke(world["device"], binding, {"kind": "audio_recording"})  # strict: AT expires_at the watch no longer consents


def completion_row(invoke, case, patch):
    from apps.devices.models import AdapterArtifact, AdapterBinding
    from apps.devices.services_adapter_core import AdapterError
    world = _adapter(caps=("status", "artifact.upload"))
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    end = case.bounds[1]
    row = fill(AdapterArtifact, {}, makerspace=world["space"], binding=binding, operation_id=uuid4(), kind="thumbnail", content_type="image/jpeg", size_bytes=10,
               object_key=f"adapter-artifacts/{world['space'].pk}/census-{uuid4().hex}", status="pending", expires_at=end)
    for at, open_ in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if open_:
            assert invoke(world["principal"], row.pk, row.object_key)[0].pk == row.pk, (case.name, at)
        else:
            with pytest.raises(AdapterError):
                invoke(world["principal"], row.pk, row.object_key)  # strict: AT expires_at a pending artifact is gone


def recording_upload(invoke, case, patch):
    from apps.devices.models import AdapterBinding, AdapterWatch
    from apps.devices.services_adapter_core import AdapterError
    from apps.devices.services_adapter_recording import RECORDING_DAYS
    world = _adapter(caps=("status", "media.stream"))
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        watch = AdapterWatch.objects.create(makerspace=world["space"], binding=binding, viewer=world["manager"],
                                           record=True, expires_at=end + timedelta(hours=1))
        invoke(world["principal"], watch.pk, {"content_type": "video/webm", "size_bytes": 1000})
        watch.refresh_from_db()
        assert watch.recording_expires_at == at + timedelta(days=RECORDING_DAYS), (case.name, at)  # elapsed days
        with pytest.raises(AdapterError) as refused:
            invoke(world["principal"], watch.pk, {"content_type": "video/webm", "size_bytes": 1000})
        assert (refused.value.status_code, refused.value.detail["code"]) == (409, "recording_already_requested")
        watch.refresh_from_db()
        assert watch.recording_expires_at == at + timedelta(days=RECORDING_DAYS)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("devices.services_adapter_artifacts", "_validate_links", validate_links),
    _case("devices.services_adapter_artifacts", "_completion_row", completion_row),
    _case("devices.services_adapter_recording", "recording_upload", recording_upload),
))
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/devices/services_adapter_artifacts.py::_validate_links",  # services_adapter_artifact_admission._validate_links
)}
# The rule moved to a function of the same shape, so the old proof is run against it.
MOVED_CASES["apps/devices/services_adapter_artifacts.py::_validate_links"] = callable_case("apps/devices/services_adapter_artifact_admission.py::_validate_links", validate_links)
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
