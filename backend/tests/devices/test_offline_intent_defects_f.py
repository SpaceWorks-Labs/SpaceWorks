"""Offline replay binds the full input, including unresolved credential digests."""
import pytest
from django.utils import timezone

from apps.devices.models import AdapterAccessLog
from tests.census.test_adapter_acks_census_D02 import _offline
from tests.census.effects_census_D02 import effects, unchanged

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]


@pytest.mark.parametrize("field", ["digest", "reason", "decided_at"])
def test_offline_replay_refuses_changed_intent_without_any_other_effect(field):
    case, item = _offline()
    item["digest"] = "a" * 64  # unknown before and after: member=None cannot bind intent
    changed = {"digest": "b" * 64, "reason": "unsupported_reason", "decided_at": item["decided_at"] - 60}
    first = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": item["operation_id"], "result": "stored"}]})
    before = effects(signed=True)
    refused = case["sim"].post("access/offline-decisions", {"decisions": [{**item, field: changed[field]}]})
    assert (refused.status_code, refused.data["code"]) == (409, "operation_conflict")
    unchanged(before, signed=True)


def test_offline_identical_replay_returns_duplicate_after_the_age_window(settings):
    case, item = _offline()
    first = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": item["operation_id"], "result": "stored"}]})
    settings.ADAPTER_OFFLINE_MAX_AGE_SECONDS = 1
    before = effects(signed=True)
    replay = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (replay.status_code, replay.data) == (200, {"results": [
        {"operation_id": item["operation_id"], "result": "duplicate"},
    ]})
    unchanged(before, signed=True)


def test_legacy_offline_key_without_a_complete_original_intent_fails_closed():
    case, item = _offline()
    AdapterAccessLog.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=item["binding_id"],
        credential_type="nfc", allowed=False, reason=item["reason"], offline=True,
        operation_id=item["operation_id"], created_at=timezone.now(),
    )
    before = effects(signed=True)
    refused = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (refused.status_code, refused.data["code"]) == (409, "operation_conflict")
    unchanged(before, signed=True)
