"""Draft replay retains HTTP creation status, not just the stored resource identity."""
import pytest
from django.urls import reverse

from apps.events.models import EventCommandReceipt
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_workflow_worlds import envelope, staged
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.staged_forms.views_member.StageDraftView:POST": ("same", "changed")}


def _draft(world, transport):
    staged(world)
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    command = request(world, reverse("member-event-stage-draft", kwargs={
        "makerspace_id": world.space.pk, "pk": world.objects["event"].pk, "stage_form_id": form.pk}),
        transport=transport, values=envelope(form.version))
    different = command.changed({"expected_version": form.version + 1})
    first = command.send()
    assert (first.status_code, first.data) == (201, {"id": assignment.pk, "version": assignment.version,
        "state": "open", "response_id": response.pk, "response_version": response.version}), first.data
    receipt = EventCommandReceipt.objects.get(event=world.objects["event"], operation_uuid=command.body["operation_id"])
    assert receipt.actor_id == world.actor.pk and receipt.response_reference == first.data
    return command, different, first


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-20: StageDraftView retries change the first HTTP status from 201 to 200")
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_stage_draft_identical_retry_preserves_the_first_status_and_effects(replay_world, transport):
    command, _different, first = _draft(replay_world, transport)
    before = command.effects()
    retry = command.send()
    with replay_assertion():
        assert (retry.status_code, retry.data) == (201, first.data)
        unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_stage_draft_changed_version_under_the_same_key_is_a_typed_conflict(replay_world, transport):
    command, different, _first = _draft(replay_world, transport)
    before = command.effects()
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)
