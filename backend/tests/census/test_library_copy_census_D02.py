"""Library copy freezes an event-owned revision and one credential receipt."""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.fields import DateTimeField

from apps.events.certificates.library import save
from apps.events.credentials.models import EventCredentialCommand
from apps.events.models_certificate_templates import EventCertificateTemplateRevision
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.events.programme.certificates.test_layers import document

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.certificates.library_views.LibraryCopyView:POST": ("same", "changed")}


@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("attempt", ["same", "changed"])
def test_library_copy_replays_the_revision_and_refuses_another_valid_revision(replay_world, transport, attempt):
    world, operation = replay_world, uuid4()
    event = world.objects["event"]
    saved = save(world.space.pk, actor=world.actor, operation_id=uuid4(), expected_version=0,
                 name="D02 library", parameters=document())
    second = save(world.space.pk, actor=world.actor, operation_id=uuid4(), expected_version=saved["version"],
                  template_id=saved["id"], name="D02 revised library", parameters=document())
    url = reverse("events-programme-tenant-admin-copy-to-event", kwargs={
        "makerspace_id": world.space.pk, "template_id": saved["id"]})
    command = request(world, url, transport=transport, values={"operation_id": str(operation),
        "expected_version": event.version, "event_id": event.pk, "revision_id": saved["revision_id"]})
    different = command.changed({"revision_id": second["revision_id"]})
    assert different.prepared.serializer.validated_data["revision_id"] != command.prepared.serializer.validated_data["revision_id"]
    first = command.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    revision = EventCertificateTemplateRevision.objects.get(pk=first.data["id"], event=event)
    receipt = EventCredentialCommand.objects.get(event=event, operation_id=operation)
    assert (receipt.actor_id, receipt.result["id"]) == (world.actor.pk, revision.pk)
    assert first.data == {"id": revision.pk, "parameters": saved["parameters"], "artwork_id": None,
                          "created_at": DateTimeField().to_representation(revision.created_at)}
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)
    if attempt == "changed":
        refused = different.send()
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before)
