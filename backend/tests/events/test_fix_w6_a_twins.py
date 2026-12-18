"""FIX-W6-A regression twins, including the shared lookup-miss normalization from decision 1236."""
import pytest
from django.shortcuts import get_object_or_404
from django.urls import reverse

from tests.events import test_fix_w6_a_feedback as feedback
from tests.events import test_fix_w6_a_native_ticket as ticket
from tests.events import test_fix_w6_a_presentation as presentation
from tests.events.collab_helpers import client_for
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = pytest.mark.django_db


def test_twin_feedback_without_the_boundary_is_the_500(monkeypatch):
    from apps.events import feedback_modes
    monkeypatch.setattr(feedback_modes, "submit_member_feedback_admitted", feedback_modes.submit_member_feedback)
    with pytest.raises(AssertionError, match="events_admission_required"):
        feedback.test_member_route_identified_feedback_is_created()


def test_twin_presentation_with_renamed_keys_breaks_the_contract(monkeypatch):
    from apps.events.profile_photos import views

    class Renamed:
        def __init__(self, data):
            self.data = {("selected_" + k[:-3] if k in ("profile_id", "membership_id") else k): v for k, v in data.items()}
    monkeypatch.setattr(views, "PresentationSerializer", Renamed)
    with pytest.raises(AssertionError):
        presentation.test_presentation_get_uses_the_declared_field_names()


def _assert_lookup_rewrite(monkeypatch, request_for, foreign_id, missing_id, model_name, *, early_concealment=False):
    # Check the actual route before exercising the legacy lookup boundary.
    foreign = request_for(foreign_id)
    missing = request_for(missing_id)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["code"] == missing.json()["code"] == "not_found"
    assert foreign.json()["detail"] == "Not found."
    assert foreign.content == missing.content

    if early_concealment:
        # Reach the legacy view lookup in the mutation control. The real
        # write route has already proved that early admission conceals it.
        monkeypatch.setattr("apps.tenant_migration.middleware.tenant_target_absent", lambda *args: False)
        assert request_for(missing_id).content == foreign.content
    monkeypatch.setattr("apps.hardware_requests.exceptions.bare_lookup_miss", lambda response: response)
    foreign = request_for(foreign_id)
    leaked = request_for(missing_id)
    assert foreign.status_code == leaked.status_code == 404
    assert foreign.json()["code"] == leaked.json()["code"] == "not_found"
    assert leaked.json()["detail"] == f"No {model_name} matches the given query."
    assert foreign.content != leaked.content


def test_twin_crew_lookup_by_get_object_or_404_is_the_oracle(monkeypatch):
    from apps.events.contributions import views_crew
    from apps.events.models import Event

    def old_event(self, pk):
        event = get_object_or_404(Event.objects.select_related("makerspace"), pk=pk, status="published")
        views_crew.crew_workflow.require_feature(event)
        return event
    monkeypatch.setattr(views_crew.CrewSignupView, "event", old_event)
    foreign = open_event(event_space("fw6a-crew-other"))
    client = client_for(account("fw6a-crew-caller"))

    def request_for(pk):
        return client.get(reverse("events-programme-member-crew-signup", kwargs={"pk": pk}))

    _assert_lookup_rewrite(monkeypatch, request_for, foreign.pk, 99999999, "Event")


def test_twin_event_card_get_object_or_404_is_the_oracle(monkeypatch):
    from apps.events import id_cards_views
    from apps.events.models import EventIdCard
    from tests.card_designs.flow_cd_world import ABSENT, rich_world, send

    def old_card(actor, pk):
        card = get_object_or_404(EventIdCard.objects.select_related("event__makerspace", "registration"), pk=pk)
        id_cards_views.organiser_event(actor, card.event_id)
        return card
    monkeypatch.setattr(id_cards_views, "organiser_card", old_card)
    world = rich_world("cdc-ec-body")

    def request_for(pk):
        return send(world.fsm, "admin-event-id-card-photo", {"pk": pk}, {"content_type": "image/png"})

    _assert_lookup_rewrite(monkeypatch, request_for, world.ec.pk, ABSENT, "EventIdCard", early_concealment=True)


def test_twin_native_ticket_without_the_origin_lookup_is_refused(monkeypatch):
    from apps.makerspaces import origin_scope_native_member as native
    monkeypatch.setattr(native, "NATIVE_MEMBER_OWNED_ROUTES",
                        native.NATIVE_MEMBER_OWNED_ROUTES - {"member-event-registration-ticket"})
    with pytest.raises(AssertionError):
        ticket.test_native_member_reads_own_ticket_and_not_anothers()
