"""Both artwork owners promote real staging bytes once; the URL is the whole intent."""
from copy import deepcopy
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError
from django.db import connection
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events import certificate_artwork_storage as storage
from apps.events.certificates import library, library_artwork
from apps.events.services_certificate_templates import reserve_artwork
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.events.programme.certificates.test_layers import document
from tests.events.test_lane_e_artwork import S3, png

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {
    "apps.events.views_certificate_templates.EventCertificateArtworkFinalizeView:POST": ("event",),
}


@pytest.mark.parametrize("owner", ["event", "library"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_artwork_finalization_retries_return_the_same_resource_without_more_storage_or_rows(
        replay_world, monkeypatch, owner, transport):
    world, fake = replay_world, S3()
    calls = []
    def client(endpoint=None):
        calls.append("client")
        return fake
    monkeypatch.setattr(storage, "_client", client)
    # S3 has no delete_object in the older reusable fake; record actual cleanup.
    def delete(**values):
        calls.append(("delete", values["Key"]))
        fake.objects.pop(values["Key"], None)
    fake.delete_object = delete
    def versions(**values):
        calls.append(("list", values["Prefix"]))
        return {"IsTruncated": False, "Versions": [{"Key": key, "VersionId": "version-one", "Size": len(value)}
            for key, value in fake.objects.items() if key.startswith(values["Prefix"])]}
    def delete_many(**values):
        for item in values["Delete"]["Objects"]:
            delete(**item)
        return {"Deleted": values["Delete"]["Objects"]}
    def head(**values):
        calls.append(("head", values["Key"]))
        if values["Key"] not in fake.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        return {"ContentLength": len(fake.objects[values["Key"]])}
    fake.list_object_versions, fake.delete_objects, fake.head_object = versions, delete_many, head
    content = png()
    if owner == "event":
        row, _ = reserve_artwork(world.objects["event"], actor=world.actor,
                                 content_type="image/png", content_length=len(content))
        name, args = "admin-event-certificate-artwork-finalize", {"pk": world.objects["event"].pk}
        action = "event.certificate_artwork_promoted"
    else:
        saved = library.save(world.space.pk, actor=world.actor, operation_id=uuid4(), expected_version=0,
                             name="D02 artwork", parameters=document())
        row, _ = library_artwork.reserve(world.space.pk, saved["id"], actor=world.actor,
                                         content_type="image/png", content_length=len(content))
        name, args = "events-programme-library-artwork-finalize", {
            "makerspace_id": world.space.pk, "template_id": saved["id"]}
        action = "event.certificate_library_artwork_promoted"
    fake.objects["staging/" + row.object_key] = content
    command = request(world, reverse(name, kwargs={**args, "artwork_id": row.pk}), transport=transport)
    assert command.body is None  # Empty StrictSerializer, no client operation key or mutable field.
    assert connection.in_atomic_block is False
    first = command.send()
    assert (first.status_code, first.json()) == (200, {"id": row.pk, "resource_id": str(row.resource_id)}), first.data
    row.refresh_from_db()
    assert row.promoted_at is not None and len(fake.puts) == 1
    assert AuditLog.objects.filter(makerspace=world.space, action=action, target_id=str(row.pk)).count() == 1
    before, objects, storage_calls = command.effects(), deepcopy(fake.objects), list(calls)
    retry = command.send()
    assert (retry.status_code, retry.json()) == (200, first.json())
    assert fake.objects == objects and len(fake.puts) == 1
    # An event retry may sweep a staging upload that an earlier cleanup left behind, and touches nothing else.
    swept = calls[len(storage_calls):]
    assert calls[:len(storage_calls)] == storage_calls and bool(swept) == (owner == "event")
    assert all(call == "client" or call[1] == "staging/" + row.object_key for call in swept), swept
    unchanged(before)
