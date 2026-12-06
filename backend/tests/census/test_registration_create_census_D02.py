"""Public and own-space collaborative registration retain canonical intent."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.models import EventRegistration
from apps.forms_schema.validation import validate_answers
from tests.census.adapters.d02_http import request
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.events.checkin_helpers import make_event

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {
    "apps.events.views_public.PublicEventRegistrationView:POST": ("public",),
    "apps.events.views_member_events.MemberCollaborativeEventRegistrationView:POST": ("collaborative",),
}


def _registration(world, kind, transport):
    schema = [{"id": "answer", "type": "short_text", "label": "Answer", "required": True, "options": []}]
    event = make_event(world.space, registration_audience="accounts", custom_form=schema)
    # A collaborative route includes events of the caller's own space too; its
    # real membership and waiver policy still run. No partnership is fabricated.
    if kind == "public":
        name, args = "public-event-register", {"makerspace_slug": world.space.slug, "public_token": event.public_token}
    else:
        name, args = "member-collaborative-event-register", {"makerspace_id": world.space.pk, "pk": event.pk}
    values = {"operation_id": str(uuid4()), "custom_answers": {"answer": "First intent"}}
    changed = {"answer": "Different intent"}
    assert validate_answers(schema, values["custom_answers"]) != validate_answers(schema, changed)
    command = request(world, reverse(name, kwargs=args), transport=transport, values=values)
    different = command.changed({"custom_answers": changed})
    first = command.send()
    row = EventRegistration.objects.get(event=event, member=world.actor)
    # Decision 1118 B5: the registration answer carries `registration_id`.
    assert (first.status_code, first.data) == (201, {"status": "registered", "registration_id": row.pk}), first.data
    assert (row.status, row.registered_via_makerspace_id) == ("registered", world.space.pk)
    assert row.custom_answers == validate_answers(schema, values["custom_answers"])
    return command, different, first


@pytest.mark.parametrize("kind", ["public", "collaborative"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_registration_create_identical_retry_preserves_the_first_response_and_effects(replay_world, kind, transport):
    command, _different, first = _registration(replay_world, kind, transport)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (201, first.data)
    unchanged(before)


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-18: public and collaborative registration drop the legacy form operation key")
@pytest.mark.parametrize("kind", ["public", "collaborative"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_registration_create_changed_answer_under_the_same_key_is_a_typed_conflict(replay_world, kind, transport):
    command, different, first = _registration(replay_world, kind, transport)
    assert first.status_code == 201
    before = command.effects()
    refused = different.send()
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)
