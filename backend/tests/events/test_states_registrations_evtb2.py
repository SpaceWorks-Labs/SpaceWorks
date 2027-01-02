"""EVT-GAP-B2 states cells for the staff registration routes not covered by the EVT-GAP-B per-status tests: the staff
registration create (POST /events/<pk>/registrations/) and the custom-answers edit (PATCH /event-registrations/<pk>/answers/),
on a PUBLISHED, a COMPLETED and a CANCELLED event (decisions 1123, 1150, 1172).

Live proof of the same bodies: test_staff_success_paths_cx5.py::test_registration_answers_and_restore_keep_the_same_row_and_audit_once.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events import services
from apps.events.models import Event, EventRegistration
from tests.events.collab_helpers import client_for
from tests.events.staff_grant_helpers import grant_fixture

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]
FORM = [{"id": "purpose", "label": "Purpose", "type": "short_text", "options": [], "required": True}]


@pytest.mark.parametrize("status", STATES)
def test_staff_registration_answers_edit_in_every_event_state(status):
    space, manager, member, event, _grant = grant_fixture(slug="evtb2-answers-" + status)
    event.custom_form = FORM
    event.save(update_fields=["custom_form"])
    registration = services.register(event, member=member, actor=manager, staff_registration=True,
                                     custom_answers={"purpose": "Original answer"})
    version = EventRegistration.objects.get(pk=registration.pk).version
    Event.objects.filter(pk=event.pk).update(status=status)
    response = client_for(manager).patch(reverse("admin-event-registration-answers", args=[registration.pk]),
                                         {"custom_answers": {"purpose": "Build a robot"}}, format="json")
    assert response.status_code == 200, response.data
    registration.refresh_from_db()
    assert registration.custom_answers == {"version": 1, "answers": [{
        "id": "purpose", "label": "Purpose", "type": "short_text", "value": "Build a robot"}]}
    assert registration.version == version + 1 and registration.status == "registered"
    assert AuditLog.objects.filter(makerspace=space, action="event.registration_answers_edited",
                                   target_id=str(registration.pk)).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_staff_registration_create_by_event_state(status):
    space, manager, member, event, _grant = grant_fixture(slug="evtb2-create-" + status)
    Event.objects.filter(pk=event.pk).update(status=status)
    response = client_for(manager).post(reverse("admin-event-registration-list", args=[event.pk]),
                                        {"member_id": member.pk}, format="json")
    if status == "published":
        assert response.status_code == 201, response.data
        row = EventRegistration.objects.get(event=event, member=member)
        assert (row.status, response.data["status"]) == ("registered", "registered")
        assert AuditLog.objects.filter(makerspace=space, action="event.registration_created").count() == 1
    else:
        assert response.status_code == 409, response.data
        assert not EventRegistration.objects.filter(event=event).exists()
