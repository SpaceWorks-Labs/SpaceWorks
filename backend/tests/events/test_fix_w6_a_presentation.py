"""FIX-W6-A item 2: the presentation GET carries the field names PresentationSerializer declares (decision 1169)."""
import pytest
from django.urls import reverse

from apps.events.models import EventRegistration
from apps.events.profile_photos.serializers import PresentationSerializer
from tests.events.collab_helpers import client_for, make_member
from tests.l2_local.test_anonymous_feedback import finished

pytestmark = pytest.mark.django_db


def test_presentation_get_uses_the_declared_field_names():
    space, _staff, member, event = finished("fw6a-pres")
    make_member(space, user=member)
    reg = EventRegistration.objects.get(event=event, member=member)
    url = reverse("events-programme-member-presentation-detail", kwargs={"makerspace_id": space.pk, "pk": event.pk})
    response = client_for(member).get(url)
    assert response.status_code == 200, response.content
    assert set(response.json()) == set(PresentationSerializer().fields)
    assert response.json()["profile_id"] is None and response.json()["membership_id"] is None
    assert reg.pk
