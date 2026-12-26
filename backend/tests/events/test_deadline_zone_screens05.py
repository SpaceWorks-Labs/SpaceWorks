"""screens-05 F14: members read event deadlines on the event's clock, so the API names that clock."""
from types import SimpleNamespace

import pytest

from apps.event_reimbursements import views_member as reimbursement_views
from apps.event_reimbursements.serializers_read import MemberSummary
from apps.events.contributions import views_crew
from apps.events.models_participation import EventParticipationSettings
from apps.events.serializers_participation import CrewSignupStateSerializer, OwnAttendanceSerializer
from apps.events.staged_forms import views_member as stage_views
from apps.events.staged_forms.serializers import StageAssignmentSerializer

EVENT = SimpleNamespace(pk=5, title="Build Weekend", starts_at="2026-12-01T03:30:00Z", timezone_name="Asia/Kolkata")


@pytest.fixture
def settings_row(monkeypatch):
    row = SimpleNamespace(attendance_free_on_no=False, crew_signup_open=True, crew_approval_required=False)
    monkeypatch.setattr(EventParticipationSettings, "for_event", classmethod(lambda cls, event: row))


def test_ticket_previews_name_the_zone(monkeypatch):
    from contextlib import nullcontext

    from apps.events import orders_claims, services_write_boundary, transfers, views_ticketing_claims as claims

    event = SimpleNamespace(**vars(EVENT), makerspace_id=1, makerspace=SimpleNamespace(slug="lab"),
                            registration_requires_approval=False)
    user = SimpleNamespace(email="other@example.com", first_name="Asha", display_name="")
    seat = SimpleNamespace(pk=1, registration_id=None, event=event, event_id=5, attendee_email="a@example.com",
                           line=SimpleNamespace(ticket_type_id=None, label="Entry"), order=SimpleNamespace(buyer=user))
    offer = SimpleNamespace(pk=1, status="pending", registration=SimpleNamespace(event=event, ticket_type_id=None), from_member=user, to_email="b@example.com")
    monkeypatch.setattr(orders_claims, "find_claim", lambda token: seat)
    monkeypatch.setattr(transfers, "find_offer", lambda token: offer)
    monkeypatch.setattr(services_write_boundary, "read_boundary", lambda event, **kwargs: nullcontext(event))
    for view in (claims.TicketClaimView, claims.TicketTransferAcceptView):
        data = view().get(SimpleNamespace(user=user), "tok").data
        assert (data["timezone_name"], data["makerspace_slug"]) == ("Asia/Kolkata", "lab")


def test_crew_signup_names_the_zone(settings_row, monkeypatch):
    empty = SimpleNamespace(order_by=lambda *args: SimpleNamespace(first=lambda: None))
    monkeypatch.setattr(views_crew, "EventCrewMember", SimpleNamespace(objects=SimpleNamespace(filter=lambda **kwargs: empty)))
    view = next(cls for cls in vars(views_crew).values() if isinstance(cls, type) and "state" in vars(cls))
    assert view().state(SimpleNamespace(user=None), EVENT)["timezone_name"] == "Asia/Kolkata"


def test_travel_support_names_the_zone(monkeypatch):
    monkeypatch.setattr(reimbursement_views, "member_event", lambda *args, **kwargs: EVENT)
    monkeypatch.setattr(reimbursement_views, "member_summary", lambda event, actor: {"available": True})
    request = SimpleNamespace(user=None, query_params={})
    assert reimbursement_views.ReimbursementView().get(request, 1, 5).data == {
        "available": True, "timezone_name": "Asia/Kolkata"}


def test_stage_response_names_the_zone(monkeypatch):
    monkeypatch.setattr(stage_views, "detail", lambda **kwargs: {"id": 9, "assignment": {"id": 2}})
    value = stage_views.owner_detail(EVENT, None, None)
    assert value == {"id": 9, "assignment": {"id": 2, "timezone_name": "Asia/Kolkata"}}


@pytest.mark.parametrize("serializer", [
    OwnAttendanceSerializer, CrewSignupStateSerializer, MemberSummary, StageAssignmentSerializer])
def test_the_zone_is_documented(serializer):
    assert "timezone_name" in serializer().fields
