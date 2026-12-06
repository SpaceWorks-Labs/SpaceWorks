"""Ordinary confirmed attendees discover Mentor Desk topics without submission standing."""
import pytest
from django.urls import reverse

from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.mentoring.models_queue import EventHelpType
from apps.events.models import HackathonApplication, HackathonConfig
from tests.events.checkin_helpers import make_event, make_member, register
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("status", ["registered", "attended"])
@pytest.mark.parametrize("key", ["events", "events.mentoring"])
def test_ordinary_attendee_topics_survive_switch_cycle_without_application_or_role(native, status, key):
    space = live_space("ordinary-mentor-topics", MODULE_KEYS)
    event = make_event(space)
    owner, outsider = make_member(space, username="attendee"), make_member(space, username="unrelated")
    registration = register(event, owner, status=status)
    EventHelpType.objects.create(event=event, makerspace=space, key="tools", label="Tool help", priority=2)
    EventHelpType.objects.create(event=event, makerspace=space, key="design", label="Design help", priority=1)
    assert not HackathonConfig.objects.filter(event=event).exists()
    assert not HackathonApplication.objects.filter(event=event).exists()
    assert not EventRoleAssignment.objects.filter(event=event).exists()
    client, foreign = member_client(owner, native), member_client(outsider, native)
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    url = reverse("events-programme-member-help-topics", kwargs=kwargs)
    missing_url = reverse("events-programme-member-help-topics", kwargs={**kwargs, "pk": 2147483647})
    before = domain_snapshot()

    def topics():
        with no_domain_writes():
            response = client.get(url)
        assert response_pair(response) == (200, None)
        assert response.data == {"count": 2, "next": None, "previous": None, "results": [
            {"key": "design", "label": "Design help"}, {"key": "tools", "label": "Tool help"}]}
        assert domain_snapshot() == before
        return response.data

    def concealed():
        with no_domain_writes():
            response = foreign.get(url)
            assert response_pair(response) == (404, "not_found")
            for probe in (client, foreign):
                missing = probe.get(missing_url)
                assert response_pair(missing) == (404, "not_found")
                assert (missing.status_code, missing.json()) == (response.status_code, response.json())
        assert domain_snapshot() == before
        return response.status_code, response.json()

    original, hidden = topics(), concealed()
    switched = disable(space, key)
    with no_domain_writes():
        denied = client.get(url)
    kind = "module" if key == "events" else "feature"
    assert response_pair(denied) == (404, kind + "_disabled")
    assert denied.data[kind] == key
    assert concealed() == hidden
    restore(space, *switched)
    assert topics() == original
    assert concealed() == hidden
    registration.refresh_from_db()
    assert (registration.member_id, registration.status) == (owner.pk, status)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("status", ["pending_approval", "waitlisted", "rejected", "cancelled"])
def test_unconfirmed_ordinary_registrants_cannot_discover_topics(native, status):
    space = live_space("unconfirmed-mentor-topics", MODULE_KEYS)
    event = make_event(space)
    owner = make_member(space)
    register(event, owner, status=status)
    EventHelpType.objects.create(event=event, makerspace=space, key="private", label="Help")
    client = member_client(owner, native)
    url = reverse("events-programme-member-help-topics", kwargs={"makerspace_id": space.pk, "pk": event.pk})
    before = domain_snapshot()
    for key in ("events", "events.mentoring"):
        switched = None
        for enabled in (True, False, True):
            if not enabled:
                switched = disable(space, key)
            elif switched is not None:
                restore(space, *switched)
            with no_domain_writes():
                response = client.get(url)
            assert response_pair(response) == (404, "not_found")
            assert domain_snapshot() == before
