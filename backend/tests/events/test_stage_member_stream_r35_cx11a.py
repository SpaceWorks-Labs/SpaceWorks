"""Live member account changes stop a stream before read or byte release."""
from types import SimpleNamespace
from contextlib import ExitStack

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.events.staged_forms.upload_models import StageFormAsset
from apps.presence.guard import MemberPresenceRequired
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, encrypted, snapshot,  # noqa: F401
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("change", [{"is_active": False}, {"access_status": "restricted"}, {"access_status": "suspended"}])
@pytest.mark.parametrize("during_read", [False, True], ids=["after-headers", "during-range-read"])
def test_member_stream_refreshes_account_before_storage_and_before_chunk_release(
        stage_owner_world, native, cold, change, during_read, monkeypatch):
    world = stage_owner_world
    size = 2 * 1024 * 1024 + 16
    StageFormAsset.objects.filter(pk=world.asset.pk).update(state="ready", expected_bytes=size, actual_bytes=size,
        canonical_mime="image/png", scan_status="skipped", sha256="a" * 64)
    client = member_client(world.owner, native)
    url = reverse("member-event-stage-file-download", kwargs={"pk": world.event.pk,
        "makerspace_id": world.space.pk, "stage_form_id": world.row.pk, "asset_id": world.asset.pk})
    reads, retained = [], []

    def revoke():
        User.objects.filter(pk=world.owner.pk).update(**change)
        retained.append(snapshot(world))
        guards.enter_context(no_writes())

    def read_range(locator, *, start, length, timeout_seconds):
        reads.append((locator.key, start, length, timeout_seconds))
        if during_read and not retained:
            revoke()
        return b"x" * length

    monkeypatch.setattr("apps.events.staged_forms.storage.storage",
        lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
    with encrypted(world, cold):
        with no_writes(http=True):
            result = client.get(url, HTTP_RANGE="bytes=2-2097160")
        assert response_pair(result) == (206, None)
        assert result["Content-Range"] == f"bytes 2-2097160/{size}"
        with monkeypatch.context() as refused_stream, ExitStack() as guards:
            calls = block_all_preparation(refused_stream)
            if not during_read:
                revoke()
            released = []
            with pytest.raises(MemberPresenceRequired) as exc:
                for chunk in result.streaming_content:
                    released.append(chunk)
        assert (type(exc.value), exc.value.code) == (MemberPresenceRequired, "membership_required")
        assert released == [] and calls == []
        assert reads == ([(world.asset.object_key, 2, 1024 * 1024, 2)] if during_read else [])
        assert snapshot(world) == retained[0] and world.signed == []
        User.objects.filter(pk=world.owner.pk).update(is_active=True, access_status="active")
        reads.clear()
        before = snapshot(world)
        with no_writes(http=True):
            restored = client.get(url, HTTP_RANGE="bytes=2-9")
            assert response_pair(restored) == (206, None)
            assert restored["Content-Range"] == f"bytes 2-9/{size}"
            assert b"".join(restored.streaming_content) == b"x" * 8
        assert reads == [(world.asset.object_key, 2, 8, 2)]
        assert snapshot(world) == before and world.signed == []
