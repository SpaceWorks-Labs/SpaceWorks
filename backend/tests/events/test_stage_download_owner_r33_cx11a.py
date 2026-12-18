"""The member file byte route also resolves private metadata before the switch."""
from types import SimpleNamespace

import pytest

from apps.events.staged_forms.upload_models import StageFormAsset
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, foreign_targets, snapshot, encrypted,  # noqa: F401
    block_preparation, request,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
@pytest.mark.parametrize("target", ["owned", "peer", "foreign", "missing"])
def test_stage_download_conceals_private_target_and_restores_exact_bytes(
        stage_owner_world, native, cold, target, monkeypatch):
    world = stage_owner_world
    if target == "foreign":
        world.foreign = foreign_targets(world)
    StageFormAsset.objects.filter(pk=world.asset.pk).update(state="ready", actual_bytes=world.asset.expected_bytes,
        canonical_mime="image/png", scan_status="skipped", sha256="a" * 64)
    client = member_client(world.peer if target == "peer" else world.owner, native)
    addressed = "owned" if target == "peer" else target
    with encrypted(world, cold):
        for enabled in (True, False, True):
            switched = disable(world.space, "events") if not enabled else None
            before = snapshot(world)
            if target == "owned" and enabled:
                reads = []
                def read_range(locator, *, start, length, timeout_seconds):
                    reads.append((locator.key, start, length, timeout_seconds))
                    return b"x" * length
                with monkeypatch.context() as store:
                    store.setattr("apps.events.staged_forms.storage.storage",
                        lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
                    with no_writes(http=True):
                        response = request(world, client, "file-download")
                        assert response_pair(response) == (200, None)
                        assert response["Content-Type"] == "image/png"
                        assert response["Content-Length"] == str(world.asset.expected_bytes)
                        assert b"".join(response.streaming_content) == b"x" * world.asset.expected_bytes
                assert reads == [(world.asset.object_key, 0, world.asset.expected_bytes, 2)]
            else:
                with monkeypatch.context() as blocked:
                    calls = block_preparation(blocked, world)
                    with no_writes(http=True):
                        denied = request(world, client, "file-download", target=addressed)
                    assert response_pair(denied) == (404, "module_disabled" if target == "owned" else "not_found")
                    assert calls == []
            assert snapshot(world) == before and world.signed == []
            if switched:
                restore(world.space, *switched)
