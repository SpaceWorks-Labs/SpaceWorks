"""In-memory provider I/O for public cover images and a submitted private stage file."""
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch


COVER_PREFIXES = {"admin-event-image": "event", "admin-event-series-image": "event-series"}
COVERS = {(route, method) for route in COVER_PREFIXES for method in ("POST", "PUT")}
STAGE = ("admin-event-stage-file-download", "GET")


@contextmanager
def cover_storage():
    # 1290 sweep: keep signature, staging, conditional promotion and normalization local to one SDK; backend/apps/inventory/public_image_cloud.py:12-19, public_image_promotion.py:41-76 and backend/apps/events/programme/cover_finalize.py:41-81
    from botocore.exceptions import ClientError
    from apps.inventory import public_image_sniff, public_image_storage

    objects = {}

    def get_object(*, Bucket, Key):
        if (Bucket, Key) not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        content, mime = objects[Bucket, Key]
        return {"Body": BytesIO(content), "ContentType": mime}

    def head_object(*, Bucket, Key):
        row = get_object(Bucket=Bucket, Key=Key)
        with row.pop("Body") as body:
            return {**row, "ContentLength": len(body.getvalue())}

    def put_object(*, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert IfNoneMatch == "*"
        if (Bucket, Key) in objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        objects[Bucket, Key] = (Body, ContentType)

    def list_object_versions(*, Bucket, Prefix, MaxKeys):
        return {"Versions": [{"Key": key, "VersionId": "null", "Size": len(content)}
                             for (bucket, key), (content, _) in objects.items()
                             if bucket == Bucket and key.startswith(Prefix)]}

    def delete_objects(*, Bucket, Delete):
        for row in Delete["Objects"]:
            assert row["VersionId"] == "null"
            objects.pop((Bucket, row["Key"]))
        return {}

    def presign_post(*, Bucket, Key, Fields, Conditions, ExpiresIn):
        return {"url": "https://upload.example.test/", "fields": {"key": Key, **Fields}}

    client = SimpleNamespace(meta=SimpleNamespace(endpoint_url="https://upload.example.test"),
        get_object=get_object, head_object=head_object, put_object=put_object,
        list_object_versions=list_object_versions, delete_objects=delete_objects,
        generate_presigned_post=presign_post,
        generate_presigned_url=lambda method, *, Params, ExpiresIn: "https://upload.example.test/" + Params["Key"])
    with patch.multiple(public_image_storage, _client=lambda: client, _public_client=lambda: client), \
            patch.object(public_image_sniff, "_client", lambda: client):
        yield objects


def staging_locator(key):
    from django.conf import settings
    from apps.storage_capabilities.presigning import public_image_staging

    locator = public_image_staging(key, private_bucket=settings.AWS_STORAGE_BUCKET_NAME)
    return locator.bucket, locator.key


def stage_cover(target, prefix, bucket_objects):
    # Upload decodable bytes to the private locator returned by the public-image presigner.
    from apps.inventory import public_image_storage as storage
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_state_builders import png_bytes

    content = png_bytes()
    object_key = storage.build_object_key(prefix, target.makerspace_id, storage.ext_for("image/png", "d07-cover.png"))
    with boundary_tenant_write(target.makerspace_id):
        storage.presigned_upload(object_key, "image/png", exact_bytes=len(content))
    bucket_objects[staging_locator(object_key)] = (content, "image/png")
    return {"object_key": object_key}


def cover_command(op, world, objects):
    from django.utils import timezone
    from datetime import timedelta
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_state_builders import png_bytes
    from tests.census.adapters.d07_sweep_batch06_events import new_event
    from tests.census.adapters.d07_sweep_batch06_series import create_series

    prefix = COVER_PREFIXES[op.bare_name]
    with boundary_tenant_write(world.space.pk):
        if prefix == "event":
            target = new_event(world)
        else:
            target, _ = create_series(world, timezone.now() + timedelta(days=3))
    body = (stage_cover(target, prefix, objects) if op.method == "PUT" else
            {"content_type": "image/png", "filename": "d07-cover.png", "size": len(png_bytes())})
    return {"pk": target.pk}, body, target


def for_actor(op, prepared, witness, objects):
    # 1290 sweep: every admitted actor attaches a different upload because the previous request consumes staging; backend/apps/events/programme/cover_finalize.py:71-79 and backend/apps/makerspaces/storage_reservations.py:112-122
    if (op.bare_name, op.method) in COVERS and op.method == "PUT":
        return replace(prepared, body=stage_cover(witness, COVER_PREFIXES[op.bare_name], objects))
    return prepared


def assert_cover(op, prepared, response, target, objects):
    # 1290 sweep: verify the upload stays staged and attachment publishes the normalized WebP; backend/apps/events/views_admin_image.py:65-80,127-133 and programme/cover_finalize.py:38-81
    if (op.bare_name, op.method) not in COVERS:
        return
    from django.conf import settings
    from apps.inventory import public_image_storage as storage

    data = response.data
    if op.method == "POST":
        key = data["object_key"]
        assert key.startswith(f"{COVER_PREFIXES[op.bare_name]}/{target.makerspace_id}/") and key.endswith(".png")
        _, staged = staging_locator(key)
        assert data.get("fields", {}).get("key") == staged or data["url"].endswith("/" + staged)
    else:
        key = prepared.body["object_key"]
        normalized = key.removesuffix(".png") + ".webp"
        content, mime = objects[settings.PUBLIC_IMAGE_BUCKET, normalized]
        assert (data["id"], data["image_url"]) == (target.pk, storage.public_url(normalized))
        assert mime == "image/webp" and content[:4] == b"RIFF" and content[8:12] == b"WEBP"
        assert staging_locator(key) not in objects


def assert_stage_file(op, response, content):
    # 1290 sweep: the streamed witness must be the complete retained file with private download headers; backend/apps/events/staged_forms/upload_reads.py:100-122
    if (op.bare_name, op.method) == STAGE:
        assert response.streaming
        assert response["Content-Type"] == "image/png"
        assert response["Content-Length"] == str(len(content))
        asset_id = response.wsgi_request.resolver_match.kwargs["asset_id"]
        assert response["Content-Disposition"] == (
            f'attachment; filename="stage-file-{asset_id}.png"; filename*=UTF-8\'\'private-filename.png'
        )
        assert response["Content-Security-Policy"] == "default-src 'none'; sandbox"


@contextmanager
def stage_storage():
    # 1290 sweep: let the real scanner lifecycle promote bytes and let the private stream read that exact version; backend/apps/events/staged_forms/upload_jobs.py:81-117 and upload_reads.py:100-122
    from apps.events.staged_forms import storage, upload_jobs
    from tests.census.adapters.d07_state_builders import png_bytes

    content = png_bytes()
    retained = {}

    def initialize(request):
        return SimpleNamespace(method="POST", url="https://upload.example.test/", fields={"key": request.staging.key},
                               expires_at=request.not_after, generation=request.generation)

    def promote(asset, actual, digest):
        assert actual == content
        retained[asset.object_key] = actual
        return "d07-final-version"

    def read_range(locator, *, start, length, timeout_seconds):
        assert (locator.bucket, locator.version_id) == ("d07-stage", "d07-final-version")
        return retained[locator.key][start:start + length]

    store = SimpleNamespace(bucket="d07-stage", initialize=initialize,
        read_uploaded=lambda asset: (content, "d07-staging-version"), promote_bytes=promote, read_range=read_range)
    with patch.object(storage, "storage", lambda: store), patch.object(upload_jobs, "scan_options", lambda: {"backend": "none"}):
        yield content


def stage_file_command(world, content):
    # 1290 sweep: submit a sensitive file reference on its owning response revision; backend/apps/events/staged_forms/upload_reads.py:54-95 and upload_snapshot.py:15-27
    from apps.events import services
    from apps.events.staged_forms import response_workflow, stage_workflow, upload_jobs, upload_workflow
    from apps.events.staged_forms.definition_models import EventStageForm
    from apps.events.staged_forms.serializers import StageResponseCommand
    from apps.events.staged_forms.trigger_service import Participant
    from apps.events.staged_forms.upload_models import StageFormAsset
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_workflow_worlds import envelope
    from tests.census.adapters.d07_sweep_batch06_events import member, new_event
    from tests.events.staged_forms.conftest import payload
    from tests.events.staged_forms.test_inline_submission import outer
    from tests.events.staged_forms.test_uploads import create_file

    with boundary_tenant_write(world.space.pk):
        owner = member(world, "stage-owner")
        target = new_event(world, publish=True)
        env = SimpleNamespace(event=target, manager=world.actor, owner=owner)
        configured = stage_workflow.configure(event_id=target.pk, actor=world.actor, data=envelope(settings={
            "slug": "d07-private-receipt", "title": "D07 private receipt", "stage": "application",
            "due_after_seconds": 86400, "lock_on_next_stage": False, "reminder_offsets": []}))
        stage = EventStageForm.objects.get(pk=configured["id"])
        schema = {"schema_version": 2, "form_id": str(stage.form_id), "revision": 1, "questions": [{
            "id": "file", "label": "Private receipt", "type": "file", "required": True, "sensitive": True,
            "file": {"purpose": "stage_form_file", "max_files": 1, "max_bytes_each": 10485760}}]}
        configured = stage_workflow.configure(event_id=target.pk, actor=world.actor, stage_form_id=stage.pk,
            data=envelope(stage.version, settings={}, schema=schema))
        stage_workflow.transition(event_id=target.pk, actor=world.actor, stage_form_id=stage.pk,
            data=envelope(configured["version"]), publish=True)
        stage.refresh_from_db()
        registration = services.register(target, member=owner, actor=world.actor, staff_registration=True)
        with outer(env) as (event, locks):
            assignment = stage_workflow.activate_locked(
                definition=stage, subject=Participant(event, owner.pk, registration, None), locks=locks)
        created = create_file(env, stage, assignment, size=len(content))
        upload_workflow.complete(event_id=target.pk, stage_form_id=stage.pk, actor=owner,
            asset_id=created["asset_id"], data=envelope(created["version"], generation=created["generation"]))
        assert upload_jobs.validate_asset(created["asset_id"]) == "ready"
        asset = StageFormAsset.objects.get(pk=created["asset_id"])
        facts = payload(stage, answers={"file": [{"asset_id": asset.pk, "generation": asset.generation, "sha256": asset.sha256}]})
        facts.pop("stage_form_id")
        response = assignment.response
        command = StageResponseCommand(data=envelope(response.version, expected_assignment_version=assignment.version, **facts))
        command.is_valid(raise_exception=True)
        data = command.validated_data
        prepared = response_workflow.prepare(response=response, actor=owner, data=data, operation_id=data["operation_id"])
        response_workflow.save(event_id=target.pk, actor=owner, response_id=response.pk, data=data, prepared=prepared)
        response.refresh_from_db()
    return {"pk": target.pk, "asset_id": asset.pk}, {"response_revision": response.current_submitted_revision.revision}
