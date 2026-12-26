import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.contributions.models_crew import EventCrewMember
from apps.events.models import EventRegistration
from apps.events.models_participation import EventParticipationSettings
from tests.events.checkin_helpers import add_membership, make_event
from tests.makerspaces.test_minors_consent import _record, _setup
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("source", ["signup", "staff-add", "staff-approve"])
def test_crew_place_requires_guardian_consent(source):
    space, staff, child = _setup("fp2-crew-minor")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events"})
    space.enabled_features = sorted(set(space.enabled_features) | {"events.crew"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    _record(space, staff, child)
    add_membership(space, child)  # the crew takes people who belong to the space
    event = make_event(space)
    settings = EventParticipationSettings.for_event(event)
    settings.crew_signup_open = True
    settings.crew_approval_required = source == "staff-approve"
    settings.save()
    signup_url = reverse("events-programme-member-crew-signup", args=[event.pk])
    child_client, staff_client = authenticated_client(child), authenticated_client(staff)

    if source == "staff-approve":
        applied = child_client.post(signup_url, {}, format="json")
        assert (applied.status_code, applied.json().get("code")) == (201, None)
        application = EventCrewMember.objects.get(event=event, member=child)
        endpoint = reverse("events-programme-admin-crew-decide", args=[event.pk, application.pk])
        client, payload = staff_client, {"approve": True, "expected_version": application.version}
    elif source == "staff-add":
        endpoint = reverse("events-programme-admin-crew", args=[event.pk])
        client, payload = staff_client, {"member_id": child.pk}
    else:
        endpoint, client, payload = signup_url, child_client, {}

    crew = EventCrewMember.objects.filter(event=event)
    before = list(crew.values("state", "registration_id", "version")), AuditLog.objects.count()
    response = client.post(endpoint, payload, format="json")

    assert (response.status_code, response.json()["code"]) == (403, "guardian_consent_required")
    assert not EventRegistration.objects.filter(event=event, member=child).exists()
    assert (list(crew.values("state", "registration_id", "version")), AuditLog.objects.count()) == before
