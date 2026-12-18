"""Withdrawn disclosure has the missing-ID body before revisions, switches or PII."""
from types import SimpleNamespace

import pytest

from apps.events.staged_forms.upload_models import StageFormAsset
from apps.payments.event_payouts.errors import PayoutError
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, encrypted, snapshot, block_preparation,  # noqa: F401
)
from tests.events.stage_disclosure_support_r36_cx11a import question, current_schema, actor_for, expected
from tests.events.test_stage_staff_download_r34_cx11a import download, submit
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
POLICIES = [(policy, withdrawal) for policy in ("organizer", "both")
            for withdrawal in ("historical", "current", "removed")] + [("finance", "removed")]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("policy,withdrawal", POLICIES)
@pytest.mark.parametrize("revision", [None, "invalid", "0", "1", "999999"])
def test_withdrawn_historical_or_current_disclosure_matches_missing_body_in_every_switch_state(
        stage_owner_world, native, cold, policy, withdrawal, revision, monkeypatch):
    world = stage_owner_world
    question(world, policy, historical=withdrawal == "historical")
    submit(world, native)
    current_schema(world, withdrawal)
    client, bodies = client_for(actor_for(world, policy), world.space, native), []
    with encrypted(world, cold):
        for enabled in (True, False, True):
            switched = disable(world.space, "events") if not enabled else None
            before = snapshot(world)
            with monkeypatch.context() as blocked:
                calls = block_preparation(blocked, world)
                def private(*args, **kwargs):
                    calls.append("private-file")
                    raise AssertionError("Withdrawn disclosure projected a private file")
                blocked.setattr(StageFormAsset.objects, "select_related", private)
                for missing in (False, True):
                    with no_writes(http=True):
                        result = download(world, client, asset_id=world.asset.pk + (999999 if missing else 0), revision=revision)
                    assert response_pair(result) == expected(policy), result.data
                    bodies.append(result.json())
                assert calls == [] and world.signed == [] and snapshot(world) == before
            if switched:
                restore(world.space, *switched)
    assert bodies == [bodies[0]] * 6


@pytest.mark.parametrize("native,policy", [(False, "organizer"), (True, "organizer"),
    (False, "finance"), (False, "both"), (True, "both")])
@pytest.mark.parametrize("withdrawal", ["current", "removed"])
@pytest.mark.parametrize("enabled", [True, False])
def test_streaming_repeats_canonical_withdrawal_policy_before_private_projection(
        stage_owner_world, native, policy, withdrawal, enabled, monkeypatch):
    if policy == "finance" and withdrawal == "current":
        # Finance-sensitive disclosure is permanent by policy; removal withdraws it.
        withdrawal = "removed"
    world = stage_owner_world
    question(world, policy)
    submit(world, native)
    client, reads = client_for(actor_for(world, policy), world.space, native), []
    def read_range(*args, **kwargs):
        reads.append(kwargs)
        raise AssertionError("Withdrawn file reached private storage")
    with monkeypatch.context() as store:
        store.setattr("apps.events.staged_forms.storage.storage",
            lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
        result = download(world, client)
    assert response_pair(result) == (200, None), getattr(result, "data", None)
    current_schema(world, withdrawal)
    switched = disable(world.space, "events") if not enabled else None
    before = snapshot(world)
    with monkeypatch.context() as blocked:
        calls = block_preparation(blocked, world)
        def private(*args, **kwargs):
            calls.append("private-file")
            raise AssertionError("Streaming withdrawal projected a private file")
        blocked.setattr(StageFormAsset.objects, "select_related", private)
        with no_writes(http=True):
            missing = download(world, client, asset_id=world.asset.pk + 999999)
        assert response_pair(missing) == expected(policy), missing.data
        with no_writes(), pytest.raises(PayoutError) as exc:
            b"".join(result.streaming_content)
        assert (exc.value.status_code, str(exc.value.detail["code"])) == expected(policy)
        assert exc.value.detail == missing.json()
        assert reads == [] and calls == [] and snapshot(world) == before
    if switched:
        restore(world.space, *switched)
        current_schema(world, "historical")
        with monkeypatch.context() as store:
            store.setattr("apps.events.staged_forms.storage.storage",
                lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
            restored_stream = download(world, client)
        assert response_pair(restored_stream) == (200, None)
        current_schema(world, withdrawal)
        before = snapshot(world)
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            blocked.setattr(StageFormAsset.objects, "select_related", private)
            with no_writes(), pytest.raises(PayoutError) as exc:
                b"".join(restored_stream.streaming_content)
            assert (exc.value.status_code, str(exc.value.detail["code"])) == expected(policy)
            assert exc.value.detail == missing.json()
            assert reads == [] and calls == [] and snapshot(world) == before
