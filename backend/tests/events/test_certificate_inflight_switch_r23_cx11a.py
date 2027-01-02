"""Designer switches are checked after object I/O and under credential locks."""
from contextlib import ExitStack, contextmanager

import pytest

from apps.core.lock_order import makerspace_write_boundary
from apps.events import services_write_boundary
from apps.events.certificates import library
from apps.events.models_certificate_templates import EventCertificateArtwork, EventCertificateTemplateRevision
from tests.events.certificate_switch_support_r23_cx11a import (
    FEATURE, assert_copied, certificate_world, request, snapshot,
)
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def disable(world):
    world.space.enabled_features.remove(FEATURE)
    with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
        world.space.save(update_fields=["enabled_features"])


def restore(world):
    world.space.enabled_features.append(FEATURE)
    world.space.save(update_fields=["enabled_features"])


def assert_off(response):
    assert response_pair(response) == (404, "feature_disabled"), response.data
    assert response.data["feature"] == FEATURE


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_library_reader_disables_designer_before_any_further_preparation_or_write(native, monkeypatch):
    world = certificate_world(native, monkeypatch)
    send = request(world, "copy")
    source = type(world.source).objects.filter(pk=world.source.pk).values().get()
    frozen, preparation = [], []
    with ExitStack() as scope, monkeypatch.context() as blocked:
        def stop_preparation(*args, **kwargs):
            preparation.append((args, kwargs))
            pytest.fail("Disabled designer reached subsequent key preparation")
        def read_disables():
            disable(world)
            frozen.append(snapshot(world))
            scope.enter_context(no_writes(http=True))
            blocked.setattr("apps.encryption.preparation.prepare_tenants", stop_preparation)
            blocked.setattr("apps.events.credentials.preparation.prepare_event_credentials", stop_preparation)
        world.on_read = read_disables
        response = send()
        assert_off(response)
        assert preparation == []
        assert world.reads == [world.source.object_key] and world.uploads == []
        assert snapshot(world) == frozen[0]
        assert EventCertificateArtwork.objects.filter(event=world.event).count() == 0
        assert EventCertificateTemplateRevision.objects.filter(event=world.event).count() == 0
    world.on_read = None
    restore(world)
    result = send()
    assert_copied(world, result)
    assert type(world.source).objects.filter(pk=world.source.pk).values().get() == source
    before, reads = snapshot(world), list(world.reads)
    with no_writes(http=True):
        replay = send()
    assert response_pair(replay) == (200, None) and replay.data == result.data
    assert snapshot(world) == before and world.reads == reads and len(world.uploads) == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("operation", ["template", "copy", "library"])
def test_saved_template_and_library_commands_recheck_designer_before_locked_receipt_replay(
        native, operation, monkeypatch):
    world = certificate_world(native, monkeypatch, images=False)
    send = request(world, operation)
    first = send()
    assert response_pair(first) == (201 if operation == "library" else 200, None), first.data
    frozen = []
    # Library save has its own canonical tenant boundary; event commands share this one.
    boundary = "boundary_tenant_write" if operation == "library" else "write_boundary"
    module = library if operation == "library" else services_write_boundary
    original = getattr(module, boundary)
    @contextmanager
    def switched(*args, **kwargs):
        disable(world)
        frozen.append(snapshot(world))
        with no_writes(http=True), original(*args, **kwargs):
            yield
    with monkeypatch.context() as timing:
        timing.setattr(module, boundary, switched)
        response = send()
    assert_off(response)
    assert len(frozen) == 1 and snapshot(world) == frozen[0]
    assert world.reads == [] and world.uploads == []
    restore(world)
    before = snapshot(world)
    with no_writes(http=True):
        replay = send()
    assert response_pair(replay) == (first.status_code, None) and replay.data == first.data
    assert snapshot(world) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("boundary_index", [2, 3, 4], ids=["reserve", "promote", "final-receipt"])
def test_library_copy_revalidates_designer_at_every_locked_write_boundary(native, boundary_index, monkeypatch):
    world = certificate_world(native, monkeypatch)
    send = request(world, "copy")
    original, calls, frozen = services_write_boundary.write_boundary, [], []
    @contextmanager
    def switched(*args, **kwargs):
        calls.append(args[0].pk)
        if len(calls) == boundary_index:
            disable(world)
            frozen.append(snapshot(world))
            with no_writes(http=True), original(*args, **kwargs):
                yield
        else:
            with original(*args, **kwargs):
                yield
    with monkeypatch.context() as timing:
        timing.setattr(services_write_boundary, "write_boundary", switched)
        response = send()
    assert_off(response)
    assert len(calls) == boundary_index and len(frozen) == 1
    assert snapshot(world) == frozen[0]
    assert len(world.uploads) == int(boundary_index > 2)
    assert EventCertificateArtwork.objects.filter(event=world.event).count() == int(boundary_index > 2)
    if boundary_index > 2:
        artwork = EventCertificateArtwork.objects.get(event=world.event)
        assert (artwork.promoted_at is not None) is (boundary_index == 4)
    assert EventCertificateTemplateRevision.objects.filter(event=world.event).count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_library_upload_disablement_retains_committed_reservation_without_preparing_promotion(native, monkeypatch):
    world = certificate_world(native, monkeypatch)
    send = request(world, "copy")
    frozen, preparation = [], []
    with ExitStack() as scope, monkeypatch.context() as blocked:
        def stop_preparation(*args, **kwargs):
            preparation.append((args, kwargs))
            pytest.fail("Disabled designer prepared artwork promotion")
        def put_disables():
            disable(world)
            frozen.append(snapshot(world))
            scope.enter_context(no_writes(http=True))
            blocked.setattr("apps.encryption.preparation.prepare_tenants", stop_preparation)
            blocked.setattr("apps.events.credentials.preparation.prepare_event_credentials", stop_preparation)
        world.on_put = put_disables
        assert_off(send())
        assert preparation == [] and snapshot(world) == frozen[0]
        artwork = EventCertificateArtwork.objects.get(event=world.event)
        assert (artwork.size_bytes, artwork.sha256, artwork.promoted_at) == (len(world.payload), "", None)
        assert world.uploads == [artwork.object_key]
        assert world.reads == [world.source.object_key, artwork.object_key]
        assert world.space.storage_bytes_used == 2 * len(world.payload)
        assert EventCertificateTemplateRevision.objects.filter(event=world.event).count() == 0
