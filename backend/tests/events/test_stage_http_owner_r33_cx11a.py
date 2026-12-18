"""R20: real private response, assignment and asset routes conceal the switch."""
import pytest

from apps.events.models import EventCommandReceipt
from apps.audit.models import AuditLog
from apps.encryption.models import MakerspaceEncryptionKey
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, foreign_targets, snapshot, encrypted,  # noqa: F401
    block_preparation, request, command_body, assert_same_result,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
OPERATIONS = ["response-read", "response-draft", "response-submit", "file-read", "file-create", "file-complete", "file-delete"]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("target", ["peer", "foreign", "missing"])
@pytest.mark.parametrize("saved", [False, True], ids=["fresh", "saved-receipt"])
def test_addressed_private_http_targets_conceal_events_on_off_and_restored(
        stage_owner_world, native, cold, operation, target, saved, monkeypatch):
    world = stage_owner_world
    client = member_client(world.peer if target == "peer" else world.owner, native)
    body = command_body(world, operation)
    if target == "foreign":
        world.foreign = foreign_targets(world)
    if saved and operation not in ("response-read", "file-read"):
        first = request(world, member_client(world.owner, native), operation, body=body)
        assert response_pair(first) == (201 if operation == "file-create" else 202 if operation == "file-complete" else 200, None)
    world.signed.clear()
    with encrypted(world, cold):
        for enabled in (True, False, True):
            switched = disable(world.space, "events") if not enabled else None
            before = snapshot(world)
            with monkeypatch.context() as blocked:
                calls = block_preparation(blocked, world)
                with no_writes(http=True):
                    denied = request(world, client, operation, target="owned" if target == "peer" else target, body=body)
                assert response_pair(denied) == (404, "not_found")
                assert calls == [] and world.signed == [] and snapshot(world) == before
            if switched:
                restore(world.space, *switched)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("saved", [False, True], ids=["fresh", "saved-receipt"])
def test_genuine_owner_keeps_typed_module_refusal_then_completes_once(
        stage_owner_world, native, cold, operation, saved, monkeypatch):
    world = stage_owner_world
    client, body = member_client(world.owner, native), command_body(world, operation)
    mutating = operation not in ("response-read", "file-read")
    status = 201 if operation == "file-create" else 202 if operation == "file-complete" else 200
    first = request(world, client, operation, body=body) if saved and mutating else None
    if first:
        assert response_pair(first) == (status, None)
    world.signed.clear()
    with encrypted(world, cold):
        switched = disable(world.space, "events")
        before = snapshot(world)
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            with no_writes(http=True):
                denied = request(world, client, operation, body=body)
            assert response_pair(denied) == (404, "module_disabled")
            assert calls == [] and world.signed == [] and snapshot(world) == before
        restore(world.space, *switched)
        receipts = EventCommandReceipt.objects.filter(event=world.event, actor=world.owner).count()
        audits = list(AuditLog.objects.filter(makerspace=world.space).order_by("pk").values_list("action", flat=True))
        keys = list(MakerspaceEncryptionKey.objects.filter(makerspace=world.space).values())
        restored = request(world, client, operation, body=body)
        assert response_pair(restored) == (status, None), restored.data
        if first:
            assert_same_result(restored.data, first.data)
        assert EventCommandReceipt.objects.filter(event=world.event, actor=world.owner).count() == receipts + int(mutating and not saved)
        effects = {"response-draft": ["event.stage_form.draft_saved"],
            "response-submit": ["event.stage_file.attached", "event.stage_form.submitted"],
            "file-create": ["event.stage_file.initiated"], "file-complete": ["event.stage_file.uploaded"],
            "file-delete": ["event.stage_file.expired"]}
        provisions = not cold and mutating and (not saved or operation.startswith("file-"))
        expected = (["encryption.dek_created"] if provisions else []) + (effects[operation] if mutating and not saved else [])
        assert list(AuditLog.objects.filter(makerspace=world.space).order_by("pk").values_list("action", flat=True)) == audits + expected
        retained_keys = list(MakerspaceEncryptionKey.objects.filter(makerspace=world.space).values())
        if provisions:
            assert keys == [] and len(retained_keys) == 1
            key = retained_keys[0]
            from apps.encryption.brokers.local import LocalMasterKeyBroker
            assert (key["makerspace_id"], key["version"], key["status"], key["broker_backend"], key["broker_key_id"]) == (
                world.space.pk, 1, "active", "local", LocalMasterKeyBroker().broker_key_id)
            assert bytes(key["wrapped_dek"]) and key["rotated_at"] is None and key["disabled_at"] is None
            assert list(AuditLog.objects.filter(makerspace=world.space, action="encryption.dek_created").values_list(
                "actor_id", "meta")) == [(None, {"makerspace_id": world.space.pk, "versions": [1]})]
        else:
            assert retained_keys == keys
        kept = snapshot(world)
        with no_writes(http=True):
            replay = request(world, client, operation, body=body)
        assert response_pair(replay) == (status, None)
        assert_same_result(replay.data, restored.data)
        assert list(MakerspaceEncryptionKey.objects.filter(makerspace=world.space).values()) == retained_keys
        assert snapshot(world) == kept


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("target", ["foreign", "missing"])
def test_draft_resolves_addressed_form_before_events_switch(stage_owner_world, native, target, monkeypatch):
    world = stage_owner_world
    if target == "foreign":
        world.foreign = foreign_targets(world)
    client, body = member_client(world.owner, native), command_body(world, "draft")
    for enabled in (True, False, True):
        switched = disable(world.space, "events") if not enabled else None
        before = snapshot(world)
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            with no_writes(http=True):
                denied = request(world, client, "draft", target=target, body=body)
            assert response_pair(denied) == (404, "not_found")
            assert calls == [] and snapshot(world) == before
        if switched:
            restore(world.space, *switched)
