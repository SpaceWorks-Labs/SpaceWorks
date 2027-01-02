"""Private download standing precedes asset, revision and module disclosure."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.accounts import rbac
from apps.events.staged_forms.upload_models import StageFormAsset
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.event_payouts.errors import PayoutError
from tests.accounts.account_factories import make_staff
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, foreign_targets, snapshot, encrypted,  # noqa: F401
    block_preparation, request, command_body,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def download(world, client, *, asset_id=None, revision="1"):
    url = reverse("admin-event-stage-file-download", kwargs={"pk": world.event.pk,
        "asset_id": world.asset.pk if asset_id is None else asset_id})
    cache.clear()
    return client.get(url, {} if revision is None else {"response_revision": revision})


def submit(world, native):
    data = command_body(world, "response-submit")
    result = request(world, member_client(world.owner, native), "response-submit", body=data)
    assert response_pair(result) == (200, None), result.data
    world.signed.clear()


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
@pytest.mark.parametrize("missing", [False, True], ids=["existing-asset", "missing-asset"])
@pytest.mark.parametrize("revision", [None, "invalid", "1", "999999"])
def test_staff_without_either_disclosure_path_gets_identical_refusal_before_private_lookup(
        stage_owner_world, native, cold, missing, revision, monkeypatch):
    world = stage_owner_world
    submit(world, native)
    actor = make_staff(world.space, username="r34-inventory", role_slug="inventory_manager")
    client = client_for(actor, world.space, native)
    assert not rbac.can(actor, rbac.Action.VIEW_FINANCE, world.space.pk)
    assert not rbac.can(actor, rbac.Action.MANAGE_EVENTS, world.space.pk)
    refused = []
    with encrypted(world, cold):
        for enabled in (True, False, True):
            switched = disable(world.space, "events") if not enabled else None
            before = snapshot(world)
            with monkeypatch.context() as blocked:
                calls = block_preparation(blocked, world)
                def private_lookup(*args, **kwargs):
                    calls.append("private-asset-lookup")
                    raise AssertionError("Private asset lookup preceded disclosure authority")
                blocked.setattr(StageFormAsset.objects, "select_related", private_lookup)
                with no_writes(http=True):
                    denied = download(world, client, asset_id=world.asset.pk + (999999 if missing else 0), revision=revision)
                assert response_pair(denied) == (403, "permission_denied"), denied.data
                refused.append(denied.json())
                assert calls == [] and snapshot(world) == before and world.signed == []
            if switched:
                restore(world.space, *switched)
    assert refused == [refused[0]] * 3


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("target", ["missing", "foreign"])
@pytest.mark.parametrize("revision", [None, "invalid", "1", "999999"])
def test_staff_authority_in_host_space_never_grants_standing_to_an_unscoped_asset(
        stage_owner_world, native, target, revision, monkeypatch):
    world = stage_owner_world
    asset_id = foreign_targets(world)[2].pk if target == "foreign" else world.asset.pk + 999999
    client = client_for(world.env.manager, world.space, native)
    for enabled in (True, False, True):
        switched = disable(world.space, "events") if not enabled else None
        before = snapshot(world)
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            with no_writes(http=True):
                denied = download(world, client, asset_id=asset_id, revision=revision)
            assert response_pair(denied) == (404, "not_found"), denied.data
            assert calls == [] and snapshot(world) == before and world.signed == []
        if switched:
            restore(world.space, *switched)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
def test_authorized_staff_download_keeps_exact_bytes_on_and_restored(stage_owner_world, native, cold, monkeypatch):
    world = stage_owner_world
    submit(world, native)
    client = client_for(world.env.manager, world.space, native)
    with encrypted(world, cold):
        for enabled in (True, False, True):
            switched = disable(world.space, "events") if not enabled else None
            before, reads = snapshot(world), []
            def read_range(locator, *, start, length, timeout_seconds):
                reads.append((locator.key, start, length, timeout_seconds))
                return b"x" * length
            with monkeypatch.context() as store:
                store.setattr("apps.events.staged_forms.storage.storage",
                    lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
                with no_writes(http=True):
                    result = download(world, client)
                    assert response_pair(result) == ((200, None) if enabled else (404, "module_disabled"))
                    if enabled:
                        assert result["Content-Type"] == "image/png"
                        assert result["Content-Length"] == str(world.asset.expected_bytes)
                        assert b"".join(result.streaming_content) == b"x" * world.asset.expected_bytes
            assert reads == ([(world.asset.object_key, 0, world.asset.expected_bytes, 2)] if enabled else [])
            assert snapshot(world) == before and world.signed == []
            if switched:
                restore(world.space, *switched)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_staff_stream_rechecks_disclosure_standing_before_private_lookup_or_bytes(stage_owner_world, native, monkeypatch):
    world = stage_owner_world
    submit(world, native)
    actor = make_staff(world.space, username="r34-stream-manager")
    client = client_for(actor, world.space, native)
    reads = []
    def read_range(*args, **kwargs):
        reads.append(kwargs)
        raise AssertionError("Revoked disclosure must not read storage")
    monkeypatch.setattr("apps.events.staged_forms.storage.storage",
        lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
    result = download(world, client)
    assert response_pair(result) == (200, None)
    inventory = world.space.roles.get(slug="inventory_manager")
    MakerspaceMembership.staff_tracks.filter(user=actor, makerspace=world.space).update(
        assigned_role=inventory, role=inventory.legacy_role)
    before = snapshot(world)
    def private_lookup(*args, **kwargs):
        raise AssertionError("Streaming refusal must precede private asset lookup")
    monkeypatch.setattr(StageFormAsset.objects, "select_related", private_lookup)
    with no_writes(), pytest.raises(PayoutError) as exc:
        b"".join(result.streaming_content)
    assert (exc.value.status_code, str(exc.value.detail["code"])) == (403, "permission_denied")
    assert reads == [] and snapshot(world) == before
