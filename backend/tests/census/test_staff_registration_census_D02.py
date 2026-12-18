"""Round 7: staff registering a member under an operation_id.

EventStaffRegistrationSerializer inherits RegistrationFormInput.operation_id
(serializers_registration_form.py:9) and views_admin_registrations.py routes it
into services_registration.register, whose only creation key is the event's
custom-form preparation (``creation_operation_id``,
services_registration_preparation.py:67). This census proves what the key
promises on the ordinary (no custom form) event: the identical retry must
return the first registration, and the same key may not register someone else.
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventRegistration
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.views_admin_registrations.EventRegistrationListView:POST": ("same", "other-member")}


def test_staff_registration_retry_and_other_member_under_one_operation_id():
    space = make_space("d02-staff-register")
    event = make_event(space)
    member, other = make_member(space, "d02-reg-one"), make_member(space, "d02-reg-two")
    client = client_for(make_staff(space))
    url = reverse("admin-event-registration-list", kwargs={"pk": event.pk})
    body = {"operation_id": str(uuid4()), "member_id": member.pk}
    first = client.post(url, body, format="json")
    assert first.status_code == 201, first.data
    assert list(EventRegistration.objects.filter(event=event).values_list("member_id", flat=True)) == [member.pk]
    assert AuditLog.objects.filter(action="event.registration_created", makerspace=space).count() == 1
    before = effects()
    replay = client.post(url, body, format="json")
    with replay_assertion():
        assert (replay.status_code, replay.data) == (201, first.data)
        unchanged(before)
        refused = client.post(url, {**body, "member_id": other.pk}, format="json")
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)
