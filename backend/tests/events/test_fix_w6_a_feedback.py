"""FIX-W6-A item 1: identified-mode feedback over HTTP must write inside the events write boundary (decision 583)."""
import pytest
from django.urls import reverse

from apps.events.models import EventFeedbackResponse
from apps.events.services_feedback import configure_survey
from tests.events.collab_helpers import client_for, make_member
from tests.l2_local.helpers import off
from tests.l2_local.test_anonymous_feedback import QUESTIONS, finished, opened

pytestmark = pytest.mark.django_db


def _identified(slug):
    space, staff, member, event = finished(slug)
    off(space, "events.anonymous_feedback")
    survey = opened(configure_survey(event, actor=staff, title="T", questions=QUESTIONS, anonymous=False))
    make_member(space, user=member)
    return space, member, event, survey


def test_member_route_identified_feedback_is_created():
    from apps.events.models import EventRegistration
    space, member, event, _survey = _identified("fw6a-mem")
    reg = EventRegistration.objects.get(event=event, member=member)
    url = reverse("member-event-feedback", kwargs={"makerspace_id": space.pk, "pk": reg.pk})
    response = client_for(member).post(url, {"answers": {"q1": "Good"}}, format="json")
    assert response.status_code == 201, response.content
    assert EventFeedbackResponse.objects.filter(registration=reg).count() == 1


def test_public_route_identified_feedback_is_created():
    space, member, event, _survey = _identified("fw6a-pub")
    url = reverse("public-event-feedback", kwargs={"makerspace_slug": space.slug, "public_token": event.public_token})
    response = client_for(member).post(url, {"answers": {"q1": "Good"}}, format="json")
    assert response.status_code == 201, response.content
    assert EventFeedbackResponse.objects.filter(registration__event=event).count() == 1
