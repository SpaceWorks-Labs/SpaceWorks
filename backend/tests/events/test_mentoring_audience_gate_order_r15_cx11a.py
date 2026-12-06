"""Attendee standing precedes owning gates; audience admission follows them."""
import pytest
from django.urls import reverse

from apps.events.audience_models import EventAudienceOrganization
from apps.events.mentoring.models_queue import EventHelpType
from apps.events.organization_audience import require_organization_audience
from apps.makerspaces.models import CommunityPolicy, MinorProfile
from apps.organizations.models import Organization, OrganizationMembership
from tests.events.checkin_helpers import make_event, make_member, register
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
AUDIENCES = {"accounts": "events.account_registration", "invite": "events.invites",
             "participating_organizations": "events.organization_audience"}
PAYLOAD = {"count": 2, "next": None, "previous": None, "results": [
    {"key": "design", "label": "Design help"}, {"key": "tools", "label": "Tool help"}]}


def audience_world(audience, native, status="registered"):
    space = live_space("mentor-audience-order", MODULE_KEYS)
    event = make_event(space, registration_audience=audience)
    owner, outsider = make_member(space, username="attendee"), make_member(space, username="outsider")
    registration = register(event, owner, status=status)
    organization = None
    if audience == "participating_organizations":
        organization = Organization.objects.create(name="Admitted organization", slug="mentor-audience")
        EventAudienceOrganization.objects.create(event=event, organization=organization)
        OrganizationMembership.objects.create(organization=organization, user=owner, status="active", granted_actions=[])
        # Prove actual live organization eligibility, independently of the topic endpoint.
        require_organization_audience(event, owner)
    EventHelpType.objects.create(event=event, makerspace=space, key="tools", label="Tool help", priority=2)
    EventHelpType.objects.create(event=event, makerspace=space, key="design", label="Design help", priority=1)
    clients = member_client(owner, native), member_client(outsider, native)
    args = {"makerspace_id": space.pk, "pk": event.pk}
    urls = [reverse("events-programme-member-help-topics", kwargs=values)
            for values in (args, {**args, "pk": 2147483647})]
    return space, event, owner, registration, organization, clients, urls


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("audience", AUDIENCES)
@pytest.mark.parametrize("status", ["registered", "attended"])
@pytest.mark.parametrize("key", ["events", "events.mentoring"])
def test_attendee_audiences_observe_owning_gates_and_restore_payload(native, audience, status, key):
    space, _, owner, registration, _, (client, outsider), (url, missing_url) = audience_world(audience, native, status)
    before = domain_snapshot()

    def concealed():
        with no_domain_writes():
            hidden = outsider.get(url)
            assert response_pair(hidden) == (404, "not_found")
            assert hidden.json() == {"detail": "Not found.", "code": "not_found"}
            for probe in (client, outsider):
                missing = probe.get(missing_url)
                assert response_pair(missing) == (404, "not_found")
                assert missing.json() == hidden.json()
        assert domain_snapshot() == before

    switched = None
    for enabled in (True, False, True):
        if not enabled:
            switched = disable(space, key)
        elif switched:
            restore(space, *switched)
        with no_domain_writes():
            response = client.get(url)
        if enabled:
            assert response_pair(response) == (200, None)
            assert response.data == PAYLOAD
        else:
            kind = "module" if key == "events" else "feature"
            assert response_pair(response) == (404, kind + "_disabled")
            assert response.data[kind] == key
        concealed()
        assert domain_snapshot() == before
    registration.refresh_from_db()
    assert (registration.member_id, registration.status) == (owner.pk, status)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("audience", AUDIENCES)
def test_enabled_topics_keep_audience_switch_admission(native, audience):
    space, _, _, _, _, (client, _), (url, _) = audience_world(audience, native)
    before = domain_snapshot()
    switched = disable(space, AUDIENCES[audience])
    with no_domain_writes():
        refused = client.get(url)
    if audience == "participating_organizations":
        assert response_pair(refused) == (403, "organization_audience_disabled")
    else:
        assert response_pair(refused) == (400, None)
        assert refused.json() == {"registration_audience": ["Enable this event audience feature first."]}
    assert domain_snapshot() == before
    restore(space, *switched)
    with no_domain_writes():
        restored = client.get(url)
    assert response_pair(restored) == (200, None)
    assert restored.data == PAYLOAD
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_existing_registration_does_not_bypass_live_organization_membership(native):
    space, _, owner, _, org, (client, _), (url, _) = audience_world("participating_organizations", native)
    OrganizationMembership.objects.filter(organization=org, user=owner).update(status="suspended")
    before = domain_snapshot()
    with no_domain_writes():
        refused = client.get(url)
    assert response_pair(refused) == (403, "organization_audience_required")
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_existing_attendance_does_not_bypass_minor_clearance(native):
    space, _, owner, _, _, (client, _), (url, _) = audience_world("accounts", native)
    CommunityPolicy.objects.update_or_create(makerspace=space, defaults={"minors_admitted": False})
    MinorProfile.objects.create(makerspace=space, user=owner, declared_under_age=True)
    before = domain_snapshot()
    with no_domain_writes():
        refused = client.get(url)
    assert response_pair(refused) == (403, "minor_not_admitted")
    assert domain_snapshot() == before
