"""A live designer refusal precedes independent preparation, including cold keys."""
from contextlib import ExitStack, contextmanager

import pytest
from django.db import connection
from django.test import override_settings

from apps.encryption import preparation, services, tenant_preparation
from apps.encryption.cache import dek_cache
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import services_write_boundary
from apps.events.certificates import library
from apps.events.credentials import preparation as credentials
from apps.events.models_certificate_templates import EventCertificateTemplateRevision
from tests.encryption.conftest import enabled_encryption
from tests.events.certificate_switch_support_r23_cx11a import (
    certificate_world, request, snapshot,
)
from tests.events.test_certificate_inflight_switch_r23_cx11a import assert_off, disable, restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def no_custody(world):
    assert connection.get_autocommit() and not connection.in_atomic_block
    assert not preparation.active_preparation()
    assert not tenant_preparation.holds_tenant_key(world.space.pk)
    assert credentials._held.get() is None


@contextmanager
def encrypted(world, cold):
    with enabled_encryption():
        if cold:
            with preparation.prepare_tenants((world.space.pk,)):
                pass
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count() == int(cold)
        dek_cache.clear()
        no_custody(world)
        try:
            yield
        finally:
            no_custody(world)
            dek_cache.clear()


def block_preparation(patch, world):
    calls = []
    no_custody(world)
    dek_cache.clear()

    def forbidden(*args, **kwargs):
        calls.append("preparation")
        pytest.fail("Disabled designer attempted independent preparation")

    def unavailable(*args, **kwargs):
        calls.append("broker")
        raise TimeoutError("Cold key broker is unavailable")

    patch.setattr(preparation, "prepare_tenants", forbidden)
    patch.setattr(credentials, "prepare_event_credentials", forbidden)
    patch.setattr(services, "configured_broker", unavailable)
    patch.setattr(services, "broker_for_backend", unavailable)
    return calls


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
@pytest.mark.parametrize("operation", ["template", "copy", "library"])
@pytest.mark.parametrize("replay", [False, True], ids=["new-command", "saved-receipt"])
def test_designer_rechecks_before_preparation_for_new_commands_and_saved_receipts(
        native, cold, operation, replay, monkeypatch):
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        world = certificate_world(native, monkeypatch, images=False)
        send = request(world, operation)
        first = send() if replay else None
        if replay:
            assert response_pair(first) == (201 if operation == "library" else 200, None)
    module = library if operation == "library" else services_write_boundary
    boundary = "boundary_tenant_write" if operation == "library" else "write_boundary"
    original, frozen, calls = getattr(module, boundary), [], []
    with encrypted(world, cold), monkeypatch.context() as timing:
        @contextmanager
        def switched(*args, **kwargs):
            disable(world)
            frozen.append(snapshot(world))
            with monkeypatch.context() as blocked:
                seen = block_preparation(blocked, world)
                calls.append(seen)
                with no_writes(http=True), original(*args, **kwargs):
                    yield
        timing.setattr(module, boundary, switched)
        response = send()
        assert_off(response)
        assert calls == [[]] and len(frozen) == 1
        assert snapshot(world) == frozen[0]
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count() == int(cold)
        assert world.reads == [] and world.uploads == []
        no_custody(world)
        timing.setattr(module, boundary, original)
        restore(world)
        result = send()
        assert response_pair(result) == (201 if operation == "library" else 200, None), result.data
        if replay:
            assert result.data == first.data
        else:
            assert result.data["id"] is not None


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
@pytest.mark.parametrize("boundary_index", [2, 3, 4], ids=["reserve", "promote", "final-receipt"])
def test_copy_refuses_before_preparation_at_each_artwork_and_final_boundary(
        native, cold, boundary_index, monkeypatch):
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        world = certificate_world(native, monkeypatch)
    send = request(world, "copy")
    original, boundaries, frozen, calls = services_write_boundary.write_boundary, [], [], []
    with ExitStack() as scope, monkeypatch.context() as timing:
        scope.enter_context(override_settings(PII_ENCRYPTION_ENABLED=False))
        # Earlier phases are real legacy commands. At the targeted boundary the
        # tenant becomes encrypted, with either no DEK or a cold existing DEK.
        @contextmanager
        def switched(*args, **kwargs):
            boundaries.append(args[0].pk)
            if len(boundaries) != boundary_index:
                with original(*args, **kwargs):
                    yield
                return
            scope.enter_context(encrypted(world, cold))
            disable(world)
            frozen.append(snapshot(world))
            with monkeypatch.context() as blocked:
                seen = block_preparation(blocked, world)
                calls.append(seen)
                with no_writes(http=True), original(*args, **kwargs):
                    yield
        timing.setattr(services_write_boundary, "write_boundary", switched)
        assert_off(send())
        assert len(boundaries) == boundary_index and calls == [[]]
        assert len(frozen) == 1 and snapshot(world) == frozen[0]
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count() == int(cold)
        assert len(world.uploads) == int(boundary_index > 2)
        assert EventCertificateTemplateRevision.objects.filter(event=world.event).count() == 0
        no_custody(world)
        timing.setattr(services_write_boundary, "write_boundary", original)
        restore(world)
        result = send()
        assert response_pair(result) == (200, None), result.data
        revision = EventCertificateTemplateRevision.objects.get(event=world.event)
        assert result.data["id"] == revision.pk and revision.artwork.promoted_at is not None
