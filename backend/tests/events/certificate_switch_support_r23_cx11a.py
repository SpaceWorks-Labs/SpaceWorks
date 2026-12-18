"""Real credential commands with an in-memory object-store transport."""
import hashlib
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import certificate_artwork_storage
from apps.events.certificates import library, print_storage
from apps.events.certificates.library_models import EventCertificateLibraryArtwork as Artwork
from apps.events.credentials.models import EventCredentialCommand
from apps.events.models_certificate_templates import EventCertificateArtwork, EventCertificateTemplateRevision
from apps.makerspaces import limits
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.events.programme.certificates.test_layers import document
from tests.events.ticketing_helpers import event_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

FEATURE = "events.certificate_designer"


def snapshot(world):
    world.space.refresh_from_db()
    return domain_snapshot(), world.space.storage_bytes_used


def certificate_world(native, monkeypatch, *, images=True):
    space = event_space("designer-r23-" + uuid4().hex[:10])
    space.enabled_features += [FEATURE]
    space.save(update_fields=["enabled_features"])
    actor = make_staff(space, username="designer-" + uuid4().hex[:10], access_status="active")
    event, client = make_event(space), client_for(actor, space, native)
    initial = library.save(space.pk, actor=actor, operation_id=uuid4(), expected_version=0,
        name="Retained source", parameters=document())
    source, payload = None, b"immutable validated artwork"
    parameters = document()
    if images:
        source = Artwork.objects.create(template_id=initial["id"],
            object_key="library/" + uuid4().hex + ".png", sha256=hashlib.sha256(payload).hexdigest(),
            size_bytes=len(payload), promoted_at=timezone.now())
        limits.add_storage(space, len(payload))
        parameters["layers"].append({"id": str(uuid4()), "order": 4, "type": "image",
            "resource_id": str(source.resource_id), "x_mm": 10, "y_mm": 10,
            "width_mm": 40, "height_mm": 30, "rotation": 0})
    saved = library.save(space.pk, actor=actor, operation_id=uuid4(), expected_version=1,
        template_id=initial["id"], name="Retained source", parameters=parameters,
        artwork_id=source.pk if source else None)
    world = SimpleNamespace(space=space, actor=actor, event=event, client=client, source=source,
        saved=saved, payload=payload, reads=[], uploads=[], on_read=None, on_put=None)
    objects = {source.object_key: payload} if source else {}
    def get_object(**kwargs):
        assert not connection.in_atomic_block
        key = kwargs["Key"]
        world.reads.append(key)
        if world.on_read and source and key == source.object_key:
            world.on_read()
        return {"Body": BytesIO(objects[key]), "VersionId": "retained-version"}
    def put_object(**kwargs):
        assert not connection.in_atomic_block
        assert kwargs["ContentType"] == "image/png" and kwargs["IfNoneMatch"] == "*"
        assert kwargs["Key"] not in objects and kwargs["Body"] == payload
        objects[kwargs["Key"]] = kwargs["Body"]
        world.uploads.append(kwargs["Key"])
        if world.on_put:
            world.on_put()
        return {}
    store = SimpleNamespace(get_object=get_object, put_object=put_object)
    monkeypatch.setattr(certificate_artwork_storage, "_client", lambda *args: store)
    monkeypatch.setattr(print_storage, "_client", lambda *args: store)
    return world


def request(world, operation):
    body = {"operation_id": str(uuid4()), "expected_version": world.event.version}
    if operation == "copy":
        url = reverse("events-programme-tenant-admin-copy-to-event", kwargs={
            "makerspace_id": world.space.pk, "template_id": world.saved["id"]})
        body.update(event_id=world.event.pk, revision_id=world.saved["revision_id"])
        method = "post"
    elif operation == "template":
        url = reverse("admin-event-certificate-template", kwargs={"pk": world.event.pk})
        body["parameters"], method = document(), "put"
    else:
        url = reverse("events-programme-tenant-admin-list", kwargs={"makerspace_id": world.space.pk})
        body.update(expected_version=0, name="Saved library receipt", parameters=document())
        method = "post"
    return lambda: getattr(world.client, method)(url, body, format="json",
        HTTP_IDEMPOTENCY_KEY=body["operation_id"])


def assert_copied(world, response):
    assert response.status_code == 200 and response.data.get("code") is None
    revision = EventCertificateTemplateRevision.objects.get(event=world.event)
    artwork = EventCertificateArtwork.objects.get(event=world.event)
    assert response.data["id"] == revision.pk
    assert (artwork.size_bytes, artwork.sha256) == (len(world.payload), world.source.sha256)
    assert artwork.promoted_at is not None and artwork.object_key != world.source.object_key
    assert world.uploads == [artwork.object_key]
    assert world.reads == [world.source.object_key, world.source.object_key, artwork.object_key]
    assert revision.artwork_id == artwork.pk
    assert revision.parameters["layers"][-1]["resource_id"] == str(artwork.resource_id)
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == 2 * len(world.payload)
    world.event.refresh_from_db()
    assert world.event.version == 2
    receipt = EventCredentialCommand.objects.get(event=world.event)
    assert receipt.result == {"id": revision.pk, "version": 2}
    assert list(AuditLog.objects.filter(makerspace=world.space,
        action__in=["event.certificate_library_copy_reserved", "event.certificate_library_artwork_copied",
                    "event.certificate_template_saved"]).order_by("pk").values_list("action", "target_id")) == [
        ("event.certificate_library_copy_reserved", str(artwork.pk)),
        ("event.certificate_library_artwork_copied", str(artwork.pk)),
        ("event.certificate_template_saved", str(revision.pk))]
