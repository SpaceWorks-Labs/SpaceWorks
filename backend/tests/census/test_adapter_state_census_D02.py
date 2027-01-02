"""Round 7: natural-state Device Adapter writers (status register, artifact completion).

- Status is a latest-observation register per binding. An equal or older
  observation answers ``stale``. A valid batch refreshes device liveness even
  if every binding is unknown. A rejected batch leaves liveness untouched.
- artifacts/<id>/complete (services_adapter_artifacts.py:162-163): bodyless; a
  ready artifact answers the same ``ready`` result without promoting or charging again.
"""
import time
from uuid import uuid4

import pytest

from apps.devices.models import AdapterArtifact, AdapterBinding, AdapterStatus, Device
from apps.devices.services_adapter_admin import unbind
from tests.census.effects_census_D02 import effects, fresh_nonce, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.area_devices, pytest.mark.area_audit]
CASES = {
    "apps.devices.views_adapter.AdapterStatusView:POST": "status",
    "apps.devices.views_adapter_media.AdapterArtifactCompleteView:POST": "artifact",
}


def _device_rows(device_id):
    row = Device.objects.filter(pk=device_id).values().get()
    return row.pop("last_seen_at"), row


def _status_case():
    case = adapter_case("d02-status-" + uuid4().hex[:6])
    case["other_device"] = Device.objects.create(makerspace=case["space"], kind="adapter", name="Unrelated bridge")
    item = {"binding_id": case["binding_id"], "observed_at": int(time.time()) - 5, "state": "idle"}
    first = case["sim"].post("status", {"items": [item]})
    assert first.status_code == 200, first.data
    assert first.data["results"] == [{"binding_id": case["binding_id"], "result": "stored"}]
    stored = AdapterStatus.objects.filter(binding_id=case["binding_id"]).values().get()
    assert stored["state"] == "idle"
    return case, item, first, stored


def _stale_retry(case, body, first, stored):
    """(retry, stored-after, device-before, device-after, effects-before, effects-after)."""
    seen, device = _device_rows(case["device"].pk)
    before = effects(signed=True, device_heartbeat=case["device"].pk)
    retry = case["sim"].post("status", body)
    after_seen, after_device = _device_rows(case["device"].pk)
    return (retry, AdapterStatus.objects.filter(binding_id=case["binding_id"]).values().get(),
            (seen, device), (after_seen, after_device), before,
            effects(signed=True, device_heartbeat=case["device"].pk))


def _assert_stale(case, first, stored, result):
    retry, stored_after, (seen, device), (after_seen, after_device), before, after = result
    assert retry.status_code == 200, retry.data
    assert (retry.data["results"], retry.data["config_version"]) == (
        [{"binding_id": case["binding_id"], "result": "stale"}], first.data["config_version"])
    assert stored_after == stored
    assert after_device == device and after_seen > seen
    assert before.observed_at <= after_seen <= after.observed_at
    fresh_nonce(before, after)
    assert after == before
    assert after.callbacks == before.callbacks


@pytest.mark.django_db(transaction=True)
def test_status_retry_is_stale_and_stores_nothing_but_the_heartbeat():
    case, item, first, stored = _status_case()
    result = _stale_retry(case, {"items": [item]}, first, stored)
    assert result[0].data["results"] == [{"binding_id": case["binding_id"], "result": "stale"}]
    _assert_stale(case, first, stored, result)


@pytest.mark.django_db(transaction=True)
def test_status_changed_state_at_the_same_observation_is_stale_without_writing():
    case, item, first, stored = _status_case()
    result = _stale_retry(case, {"items": [{**item, "state": "running"}]}, first, stored)
    assert (result[0].status_code, result[1]["state"]) == (200, "idle")
    _assert_stale(case, first, stored, result)


@pytest.mark.django_db(transaction=True)
def test_status_refreshes_liveness_for_an_unbound_target_only_after_batch_validation():
    case, item, _first, _stored = _status_case()
    device_id = case["device"].pk
    unknown = {**item, "binding_id": str(uuid4())}
    before = effects(signed=True)
    invalid = case["sim"].post("status", {"items": [unknown, {**item, "observed_at": "invalid"}]})
    assert (invalid.status_code, invalid.data.get("code")) == (400, "invalid_payload")
    unchanged(before, signed=True)

    unbind(case["manager"], AdapterBinding.objects.get(pk=case["binding_id"]))
    seen, device = _device_rows(device_id)
    before = effects(signed=True, device_heartbeat=device_id)
    result = case["sim"].post("status", {"items": [item]})
    assert (result.status_code, result.data.get("code"), result.data["results"]) == (
        200, None, [{"binding_id": case["binding_id"], "result": "unknown_binding"}])
    after_seen, after_device = _device_rows(device_id)
    after = effects(signed=True, device_heartbeat=device_id)
    assert after_device == device and seen < after_seen
    assert before.observed_at <= after_seen <= after.observed_at
    fresh_nonce(before, after)
    assert after == before and after.callbacks == before.callbacks


@pytest.mark.django_db(transaction=True)
def test_status_fingerprint_detects_mutation_of_an_unrelated_device():
    case, item, first, stored = _status_case()
    result = list(_stale_retry(case, {"items": [item]}, first, stored))
    _assert_stale(case, first, stored, result)
    Device.objects.filter(pk=case["other_device"].pk).update(name="Unexpected rewrite")
    result[-1] = effects(signed=True, device_heartbeat=case["device"].pk)
    with pytest.raises(AssertionError):
        _assert_stale(case, first, stored, result)


@pytest.mark.django_db(transaction=True)
def test_artifact_completion_retry_answers_ready_without_promoting_or_charging_again(settings, monkeypatch):
    # The promotion PUT asserts it runs outside any atomic block, so this case
    # needs real transactions (as tests/devices/test_artifact_completion_wp_prodfix5.py).
    from tests.devices.test_artifact_reserved_signer_wp_prodfix1 import real_artifact
    case, _body, _declared, row, debt, provider, objects, _failing = real_artifact(settings, monkeypatch, ready=True)
    puts, keys = provider.put_object.call_count, dict(objects)
    before = effects(signed=True)
    replay = case["sim"].post(f"artifacts/{row.pk}/complete")
    assert (replay.status_code, replay.data) == (200, {"artifact_id": str(row.pk), "status": "ready"})
    assert AdapterArtifact.objects.filter(pk=row.pk).values_list("status", flat=True).get() == "ready"
    assert (provider.put_object.call_count, objects) == (puts, keys)
    unchanged(before, signed=True)
