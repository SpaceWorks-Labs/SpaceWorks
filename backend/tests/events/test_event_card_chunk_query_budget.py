from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.card_designs import designs, job_outputs, job_runner, resolution, tokens
from apps.card_designs.cards import context_for, document_for
from apps.card_designs.default_templates.builders import Builder, document
from apps.card_designs.models import CardJob
from apps.events.contributions.models_crew import EventCrewMember
from apps.events.hackathons.admission_models import HackathonApplication
from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
from apps.events.judging.models_definitions import HackathonTrack
from apps.events.models import EventFormRevision, EventIdCard, EventOrganizer
from apps.events.submissions.models_projects import HackathonSubmission
from apps.organizations.models import Organization
from tests.parity_0120.e_b2.helpers import live_event, register

pytestmark = pytest.mark.django_db
KIND = "event_card"


def _publish_design(space, event, actor):
    layers = Builder("chunk-query-budget").text(
        "Holder answers", "{{field:shirt}} {{field:private}} {{email}}", 5, 5, 70, 10,
    )
    design, _ = resolution.get_or_create(space, KIND, actor=actor, event=event)
    draft = document("cr80-landscape", 85.6, 53.98, layers.layers)
    saved = designs.save(actor, design, draft, expected_revision=design.revision)
    designs.publish(actor, saved)


def test_ten_and_fifty_event_cards_share_a_query_budget_and_match_single_card_values(
        monkeypatch, django_assert_num_queries):
    now = datetime(2026, 11, 10, 12, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    monkeypatch.setattr("apps.card_designs.images._read_public_image", Mock(return_value=b"logo"))
    monkeypatch.setattr("apps.card_designs.storage.read_optional", Mock(return_value=None))
    space, event, manager = live_event("event-card-chunk")
    org = Organization.objects.create(name="Organiser One", slug="event-chunk-org", logo_key="organiser.png")
    EventOrganizer.objects.create(event=event, organization=org)
    EventFormRevision.objects.create(event=event, form_key="registration", revision=1, schema={"questions": [
        {"key": "shirt", "type": "text"},
        {"key": "private", "type": "text", "sensitive": True},
    ]})
    _publish_design(space, event, manager)

    holders = [register(space, event, f"holder-{i}", custom_answers={"shirt": f"Size {i}", "private": "Hidden"})
               for i in range(50)]
    cards = [EventIdCard.objects.create(
        makerspace=space, event=event, registration=registration, person=person,
        printed_name=person.username, valid_until=event.ends_at,
    ) for person, registration in holders]
    person, registration = holders[0]
    tokens.mint(KIND, cards[0])
    EventCrewMember.objects.create(makerspace=space, event=event, member=person, registration=registration,
                                   state="approved", crew_role="Door")
    tracks = [HackathonTrack.objects.create(event=event, name=f"Track {n}", order=n) for n in (4, 2, 3, 1)]
    for index, name, track_ids in (
        (1, "Team One", [track.pk for track in tracks]),
        (49, "Team Two", [tracks[0].pk]),
    ):
        person, registration = holders[index]
        application = HackathonApplication.objects.create(event=event, member=person, registration=registration)
        team = HackathonTeam.objects.create(event=event, leader=person, name=name, normalized_name=name.lower())
        HackathonTeamMember.objects.create(event=event, member=person, team=team, application=application,
                                           creator=person, state="active")
        HackathonSubmission.objects.create(event=event, team=team, track_ids=track_ids)

    ids = [card.pk for card in cards]
    expected = []
    for card in cards:
        doc = document_for(KIND, card)
        expected.append((doc, context_for(KIND, card, doc)))
    values = [context.values for _, context in expected]
    assert values[0]["crew_kind"] == "Door"
    assert values[1]["team"] == "Team One"
    assert values[1]["track"] == "Track 1 \u00b7 Track 2 \u00b7 Track 3"
    assert values[0]["organisation"] == org.name
    assert values[0]["field:shirt"] == "Size 0"
    assert values[49]["field:shirt"] == "Size 49"
    assert (values[49]["team"], values[49]["track"]) == ("Team Two", "Track 4")
    assert all("field:private" not in row for row in values)

    def sheets(rows, **kwargs):
        assert rows == expected[:len(rows)]
        return bytes([len(rows)])

    monkeypatch.setattr(job_outputs, "render_sheets", sheets)
    job = CardJob(makerspace=space, kind="bulk_sheet", scope="event", scope_id=event.pk)

    def render_chunk(size):
        loaded = job_runner._cards(job, KIND, ids[:size])
        return job_outputs.render_chunk(job, KIND, loaded)

    with CaptureQueriesContext(connection) as baseline:
        assert render_chunk(10) == (bytes([10]), "application/pdf", [])
    for size in (10, 50):
        with CaptureQueriesContext(connection) as captured, django_assert_num_queries(len(baseline)):
            assert render_chunk(size) == (bytes([size]), "application/pdf", [])
        assert len(captured) == len(baseline)
