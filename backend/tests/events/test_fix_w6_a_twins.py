"""FIX-W6-A stubbed twins (decision 1135): each re-creates the OLD behaviour by patching only the fixed seam, then proves
the exact assertion of the matching test fails. Nothing shared is reverted."""
import pytest
from django.shortcuts import get_object_or_404

from tests.events import test_fix_w6_a_crew_oracle as crew
from tests.events import test_fix_w6_a_feedback as feedback
from tests.events import test_fix_w6_a_native_ticket as ticket
from tests.events import test_fix_w6_a_presentation as presentation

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


def test_twin_crew_lookup_by_get_object_or_404_is_the_oracle(monkeypatch):
    from apps.events.contributions import views_crew
    from apps.events.models import Event

    def old_event(self, pk):
        event = get_object_or_404(Event.objects.select_related("makerspace"), pk=pk, status="published")
        views_crew.crew_workflow.require_feature(event)
        return event
    monkeypatch.setattr(views_crew.CrewSignupView, "event", old_event)
    with pytest.raises(AssertionError):
        crew.test_foreign_and_missing_event_answer_byte_identical_404("events-programme-member-crew-signup", "get")


def test_twin_event_card_get_object_or_404_is_the_oracle(monkeypatch):
    from apps.events import id_cards_views
    from apps.events.models import EventIdCard
    from tests.card_designs import test_flow_cd_card_routes as routes

    def old_card(actor, pk):
        card = get_object_or_404(EventIdCard.objects.select_related("event__makerspace", "registration"), pk=pk)
        id_cards_views.organiser_event(actor, card.event_id)
        return card
    monkeypatch.setattr(id_cards_views, "organiser_card", old_card)
    with pytest.raises(AssertionError):
        routes.test_event_id_card_missing_and_foreign_ids_have_identical_bodies()


def test_twin_native_ticket_without_the_origin_lookup_is_refused(monkeypatch):
    from apps.makerspaces import origin_scope_native_member as native
    monkeypatch.setattr(native, "NATIVE_MEMBER_OWNED_ROUTES",
                        native.NATIVE_MEMBER_OWNED_ROUTES - {"member-event-registration-ticket"})
    with pytest.raises(AssertionError):
        ticket.test_native_member_reads_own_ticket_and_not_anothers()
