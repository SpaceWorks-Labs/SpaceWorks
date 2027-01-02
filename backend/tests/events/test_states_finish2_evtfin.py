"""EVT-FINISH states cells, part 2 (decisions 1123, 1150, 1172, 1207, 1224). Every answer was observed on the real route
(efin-4) and is pinned exactly, on a PUBLISHED, a COMPLETED and a CANCELLED event unless a state is named.

* station badge receipts POST: the station cookie proves the session; the receipt write reads no event status, so it records
  one print in every state (200 `recorded: 1`);
* certificate library import-from-event POST: captures the event's own saved revision into the space library and reads no
  event status (201 in every state);
* member and public event feedback POST: an open survey takes an answer from a published or a completed event (201); a
  cancelled (or draft) event is invisible to feedback: member 404 `feedback_not_found`, public 404 `not_found`, no row written.
"""
from copy import deepcopy
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.certificate_templates import DEFAULT_CERTIFICATE_TEMPLATE
from apps.events.models import Event, EventBadgePrint, EventFeedbackResponse, EventRegistration
from apps.events.services_feedback import configure_survey
from tests.events.collab_helpers import client_for, make_member
from tests.events.test_event_checkin_station import station_settings  # noqa: F401  (autouse)
from tests.events.test_station_badge_routes_cx5 import body as station_body, call, desk  # noqa: F401
from tests.l2_local.helpers import off
from tests.l2_local.test_anonymous_feedback import QUESTIONS, finished, opened

pytestmark = pytest.mark.django_db(transaction=True)
STATES = ["published", "completed", "cancelled"]


def _set(event, status):
    Event.objects.filter(pk=event.pk).update(status=status)


@pytest.mark.parametrize("status", STATES)
def test_station_badge_receipts_are_recorded_in_every_event_state(desk, status):
    _space, event, _manager, _member, registration, _credentials, api = desk
    _set(event, status)
    response = call(api, desk, "badge-receipts", station_body(desk))
    assert (response.status_code, response.json()) == (200, {"recorded": 1, "duplicates": 0}), response.content
    row = EventBadgePrint.objects.get(event=event)
    assert (row.registration_id, row.method) == (registration.pk, "station")


@pytest.mark.parametrize("status", STATES)
def test_a_saved_certificate_revision_is_imported_into_the_library_in_every_event_state(status, monkeypatch):
    from tests.events.test_certificate_artwork_routes_cx5 import S3, grant_fixture, storage
    from apps.events.models import EventCertificateTemplateRevision
    from apps.events.certificates.library_models import EventCertificateLibraryTemplate as Template
    space, manager, _editor, event, _grant = grant_fixture(slug="efin-imp-" + status)
    space.enabled_features = sorted({*space.enabled_features, "events.certificate_designer"})
    space.save(update_fields=["enabled_features"])
    monkeypatch.setattr(storage, "_client", lambda endpoint: S3())
    client = client_for(manager)
    made = client.post(f"/api/v1/admin/events/{event.pk}/certificate-template/",
                       {"parameters": deepcopy(DEFAULT_CERTIFICATE_TEMPLATE)}, format="json")
    assert made.status_code == 201, made.data
    revision = EventCertificateTemplateRevision.objects.get(event=event)
    _set(event, status)
    url = reverse("events-programme-tenant-admin-import-event", kwargs={"makerspace_id": space.pk})
    response = client.post(url, {"operation_id": str(uuid4()), "expected_version": 0, "event_id": event.pk,
                                 "revision_id": revision.pk, "name": "Imported"}, format="json")
    assert response.status_code == 201, response.data
    assert (response.data["name"], response.data["version"]) == ("Imported", 1)
    assert Template.objects.filter(makerspace=space, name="Imported").count() == 1


def _identified(slug, status):
    space, staff, member, event = finished(slug)
    off(space, "events.anonymous_feedback")
    opened(configure_survey(event, actor=staff, title="T", questions=QUESTIONS, anonymous=False))
    make_member(space, user=member)
    _set(event, status)
    return space, member, event


@pytest.mark.parametrize("status", STATES)
def test_member_feedback_is_taken_unless_the_event_is_cancelled(status):
    space, member, event = _identified("efin-fbm-" + status, status)
    registration = EventRegistration.objects.get(event=event, member=member)
    url = reverse("member-event-feedback", kwargs={"makerspace_id": space.pk, "pk": registration.pk})
    response = client_for(member).post(url, {"answers": {"q1": "Good"}}, format="json")
    if status == "cancelled":
        assert (response.status_code, response.data["code"]) == (404, "feedback_not_found"), response.data
        assert not EventFeedbackResponse.objects.filter(registration=registration).exists()
    else:
        assert response.status_code == 201 and response.data["certificate"] is None, response.data
        assert EventFeedbackResponse.objects.filter(registration=registration).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_public_feedback_is_taken_unless_the_event_is_cancelled(status):
    space, member, event = _identified("efin-fbp-" + status, status)
    url = reverse("public-event-feedback", kwargs={"makerspace_slug": space.slug, "public_token": event.public_token})
    response = client_for(member).post(url, {"answers": {"q1": "Good"}}, format="json")
    if status == "cancelled":
        assert (response.status_code, response.data["code"]) == (404, "not_found"), response.data
        assert not EventFeedbackResponse.objects.filter(registration__event=event).exists()
    else:
        assert response.status_code == 201, response.data
        assert EventFeedbackResponse.objects.filter(registration__event=event).count() == 1
