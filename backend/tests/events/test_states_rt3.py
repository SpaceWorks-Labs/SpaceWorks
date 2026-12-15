"""REG-TRIAGE-3 event state coverage for staff feedback and ID-card writes."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.feedback_templates import FEEDBACK_TEMPLATES
from apps.events.models import Event, EventFeedbackSurvey, EventIdCard
from tests.events.collab_helpers import client_for, make_staff
from tests.events.ticketing_helpers import event_space, open_event
from tests.parity_0120.e_b2.helpers import live_event, publish_badge, register

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]

STATES = ["published", "completed", "cancelled"]
QUESTIONS = [
    {"id": "experience", "label": "How was it?", "type": "short_text", "required": False, "options": []},
]


def _end_event(event):
    now = timezone.now()
    event.starts_at = now - timedelta(hours=2)
    event.ends_at = now - timedelta(hours=1)
    event.save(update_fields=["starts_at", "ends_at"])


@pytest.fixture
def feedback_event():
    space = event_space("rt3-feedback")
    event = open_event(space)
    _end_event(event)
    return client_for(make_staff(space)), event


@pytest.mark.parametrize("status", STATES)
def test_staff_configures_feedback_survey_by_event_state(feedback_event, status):
    client, event = feedback_event
    original = [{**QUESTIONS[0], "id": "original", "label": "Original question"}]
    survey = EventFeedbackSurvey.objects.create(event=event, title="Original survey", questions=original)
    Event.objects.filter(pk=event.pk).update(status=status)

    response = client.put(
        reverse("admin-event-feedback-survey", kwargs={"pk": event.pk}),
        {"title": "Workshop feedback", "questions": QUESTIONS},
        format="json",
    )

    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    survey.refresh_from_db()
    assert (survey.title, survey.questions, survey.is_open) == ("Workshop feedback", QUESTIONS, False)


@pytest.mark.parametrize("status", STATES)
def test_staff_opens_feedback_survey_by_event_state(feedback_event, status):
    client, event = feedback_event
    survey = EventFeedbackSurvey.objects.create(event=event, title="Feedback", questions=QUESTIONS)
    Event.objects.filter(pk=event.pk).update(status=status)
    surveys = EventFeedbackSurvey.objects.filter(pk=survey.pk)
    before = surveys.values().get()

    response = client.post(reverse("admin-event-feedback-survey-open", kwargs={"pk": event.pk}), {}, format="json")

    if status == "cancelled":
        assert (response.status_code, response.data["code"]) == (409, "invalid_transition"), response.data
        assert surveys.values().get() == before
        assert not AuditLog.objects.filter(makerspace_id=event.makerspace_id,
                                           action="event.feedback_survey_opened").exists()
    else:
        assert (response.status_code, response.data.get("code")) == (200, None), response.data
        survey.refresh_from_db()
        assert survey.is_open is True and survey.opened_at is not None and survey.closed_at is None


@pytest.mark.parametrize(
    "status,already_closed",
    [
        ("published", False),
        ("completed", False),
        ("cancelled", False),
        pytest.param("cancelled", True, id="cancelled-already-closed"),
    ],
)
def test_staff_closes_feedback_survey_by_event_state(feedback_event, status, already_closed):
    client, event = feedback_event
    now = timezone.now()
    # The cancellation workflow normally closes the survey. Also pin the route's behavior
    # when the survey is still open, since the close command checks the survey's own state.
    survey = EventFeedbackSurvey.objects.create(
        event=event, title="Feedback", questions=QUESTIONS, is_open=not already_closed,
        opened_at=now - timedelta(minutes=30), closed_at=now if already_closed else None,
    )
    Event.objects.filter(pk=event.pk).update(status=status)
    surveys = EventFeedbackSurvey.objects.filter(pk=survey.pk)
    before = surveys.values().get()

    response = client.post(reverse("admin-event-feedback-survey-close", kwargs={"pk": event.pk}), {}, format="json")

    if already_closed:
        assert (response.status_code, response.data["code"]) == (409, "invalid_transition"), response.data
        assert surveys.values().get() == before
        assert not AuditLog.objects.filter(makerspace_id=event.makerspace_id,
                                           action="event.feedback_survey_closed").exists()
    else:
        assert (response.status_code, response.data.get("code")) == (200, None), response.data
        survey.refresh_from_db()
        assert survey.is_open is False and survey.closed_at >= now
        assert survey.opened_at == before["opened_at"]


@pytest.mark.parametrize("status", STATES)
def test_staff_applies_feedback_template_by_event_state(feedback_event, status):
    client, event = feedback_event
    survey = EventFeedbackSurvey.objects.create(event=event, title="Original survey", questions=QUESTIONS)
    Event.objects.filter(pk=event.pk).update(status=status)

    response = client.post(
        reverse("admin-event-feedback-template", kwargs={"pk": event.pk}),
        {"template": "quick_pulse"},
        format="json",
    )

    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    survey.refresh_from_db()
    assert (survey.title, survey.questions) == FEEDBACK_TEMPLATES["quick_pulse"]
    assert survey.is_open is False


@pytest.fixture
def card_event():
    space, event, manager = live_event("rt3-cards")
    _end_event(event)
    publish_badge(space, event, manager)
    _, registration = register(space, event)
    return client_for(manager), event, registration


@pytest.fixture
def issued_card(card_event):
    client, event, registration = card_event
    response = client.post(reverse("admin-event-id-cards", kwargs={"pk": event.pk}), {}, format="json")
    assert response.status_code == 200 and response.data == {"issued": 1, "revoked": 0}, response.data
    return client, event, EventIdCard.objects.get(event=event, registration=registration)


@pytest.mark.parametrize("status", STATES)
def test_staff_issues_event_id_cards_by_event_state(card_event, status):
    client, event, registration = card_event
    Event.objects.filter(pk=event.pk).update(status=status)
    cards = EventIdCard.objects.filter(event=event, registration=registration)
    assert not cards.exists()

    response = client.post(reverse("admin-event-id-cards", kwargs={"pk": event.pk}), {}, format="json")

    if status == "cancelled":
        assert (response.status_code, response.data["code"]) == (404, "not_found")
        assert not cards.exists()
        return
    assert response.status_code == 200 and response.data == {"issued": 1, "revoked": 0}, response.data
    card = cards.get()
    assert (card.status, card.person_id, card.valid_until) == (
        EventIdCard.Status.ACTIVE, registration.member_id, event.ends_at + timedelta(days=1),
    )


@pytest.mark.parametrize("status", STATES)
def test_staff_sets_event_id_card_role_by_event_state(issued_card, status):
    client, event, card = issued_card
    assert (card.role, card.role_locked) == (EventIdCard.Role.ATTENDEE, False)
    Event.objects.filter(pk=event.pk).update(status=status)

    response = client.patch(
        reverse("admin-event-id-card", kwargs={"pk": card.pk}), {"role": "organiser"}, format="json",
    )

    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    card.refresh_from_db()
    assert (card.role, card.role_locked) == (EventIdCard.Role.ORGANISER, True)


@pytest.mark.parametrize("status", STATES)
def test_staff_revokes_event_id_card_by_event_state(issued_card, status):
    client, event, card = issued_card
    assert card.status == EventIdCard.Status.ACTIVE and card.revoked_at is None
    Event.objects.filter(pk=event.pk).update(status=status)

    response = client.post(
        reverse("admin-event-id-card-revoke", kwargs={"pk": card.pk}), {"reason": "Left"}, format="json",
    )

    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    card.refresh_from_db()
    assert card.status == EventIdCard.Status.REVOKED and card.revoked_at is not None
    assert card.revoked_reason == "Left"
