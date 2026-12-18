"""Local library versions and private certificate artwork for the HTTP matrix."""
from contextlib import contextmanager
from io import BytesIO
from unittest.mock import Mock, patch
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import new_event
from tests.census.adapters.d07_state_builders import png_bytes


CREATE = ("events-programme-tenant-admin-list", "POST")
COPY = ("events-programme-tenant-admin-copy-to-event", "POST")
CAPTURE = ("events-programme-tenant-admin-import-event", "POST")
FINALIZE = ("events-programme-library-artwork-finalize", "POST")
CASES = {CREATE, COPY, CAPTURE, FINALIZE}
NAME = "D07 reviewed certificate"


@contextmanager
def artwork_io():
    # 1290 sweep: keep conditional promotion and normalized PNG validation live on a local versioned bucket; backend/apps/events/certificate_artwork_storage.py:25-52,86-122
    from apps.events import certificate_artwork_storage as storage

    objects = {}
    client = Mock()

    def get(*, Bucket, Key):
        return {"Body": BytesIO(objects[Key]), "VersionId": "d07-final"}

    def put(*, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert ContentType == "image/png" and IfNoneMatch == "*" and Key not in objects
        objects[Key] = Body

    client.get_object.side_effect = get
    client.put_object.side_effect = put
    client.generate_presigned_url.return_value = "https://storage.example.test/upload"
    with patch.object(storage, "_client", return_value=client), patch.object(
            storage, "delete_all_versions", side_effect=lambda _client, *, bucket, key: objects.pop(key, None)):
        yield objects


def control(case, world, objects):
    # 1290 sweep: separate the version-zero library creates from copying an exact revision to its live event; backend/apps/events/certificates/library.py:63-117,156-168 and library_capture.py:24-38
    from apps.events.certificate_templates import normalize_certificate_template
    from apps.events.certificates import library, library_artwork
    from apps.events.services_certificate_templates import save_template

    document = normalize_certificate_template({})
    if case == CREATE:
        return {}, envelope(name=NAME, parameters=document), document
    if case == CAPTURE:
        event = new_event(world)
        revision = save_template(event, actor=world.actor, parameters=document)
        return {}, envelope(event_id=event.pk, revision_id=revision.pk, name=NAME), document
    template = library.save(world.space.pk, actor=world.actor, operation_id=uuid4(), expected_version=0,
                            name=NAME, parameters=document)
    bindings = {"template_id": template["id"]}
    if case == COPY:
        event = new_event(world)
        return bindings, envelope(event.version, event_id=event.pk, revision_id=template["revision_id"]), document

    # 1290 sweep: stage the upload reserved for this library template; backend/apps/events/certificates/library_artwork.py:11-40
    from apps.events.certificate_artwork_storage import staging_key

    content = png_bytes()
    row, _ = library_artwork.reserve(world.space.pk, template["id"], actor=world.actor,
                                     content_type="image/png", content_length=len(content))
    objects[staging_key(row.object_key)] = content
    return {**bindings, "artwork_id": row.pk}, {}, row


def assert_control(case, response, witness):
    # 1290 sweep: check the promoted resource identity or the exact copied certificate parameters; backend/apps/events/certificates/library_artwork_views.py:38-43 and library_views.py:147-171
    data = response.data
    if case == FINALIZE:
        assert (data["id"], str(data["resource_id"])) == (witness.pk, str(witness.resource_id))
    else:
        assert data["id"] > 0 and data["parameters"] == witness and data["artwork_id"] is None
        if case != COPY:
            assert (data["name"], data["version"]) == (NAME, 1) and data["revision_id"] > 0
