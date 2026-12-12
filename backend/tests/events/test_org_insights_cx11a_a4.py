"""A4 organization analytics: filtered source consumers, web-only governance preserved."""
import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.route_support_cx11a_a4 import exact, send
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("key", ["events", "events.space_insights"])
def test_organization_insights_omit_disabled_host_and_restore_exact_suppressed_aggregate(key):
    space, client, foreign, rows = world(False)
    event, org, actor = rows["event"], rows["programme"].organization, rows["role"].member
    apps.get_model("organizations", "OrganizationMembership").objects.create(organization=org, user=actor,
        governance_actions=["manage_organization_profile"])
    apps.get_model("events", "EventOrganizer").objects.create(event=event, organization=org)
    type(event).objects.filter(pk=event.pk).update(starts_at=timezone.now() - timezone.timedelta(days=1))
    registration_model = apps.get_model("events", "EventRegistration")
    type(rows["registration"]).objects.filter(pk=rows["registration"].pk).update(status="attended")
    for i in range(9):
        user = make_member(space, username=f"a4-insight-attendee-{i}")
        registration_model.objects.create(event=event, member=user, name=user.username, email=user.email, phone="1234567890", status="attended")
    name, args = "events-programme-admin-organization-insights", {"pk": org.pk}
    def check(on):
        data = exact(send(client, name, args, method="get"))
        assert [(r["event_id"], r["attended"]) for r in data["top_events"]] == ([(event.pk, 10)] if on else [])
        assert data["returning"] == ({"suppressed": False, "attendees": 10, "returning_percent": 0.0} if on else
                                     {"suppressed": True, "attendees": None, "returning_percent": None})
        with no_domain_writes():
            exact(send(foreign, name, args, method="get"), 404, "not_found")  # 481/494: no org standing
            exact(send(foreign, name, {"pk": 2147483647}, method="get"), 404, "not_found")
    check(True)
    before = domain_snapshot()
    field, original = disable(space, key)
    with no_domain_writes():
        check(False)  # policy: one disabled host never hides other allowed organizations/hosts
    assert domain_snapshot() == before
    restore(space, field, original)
    check(True)
    assert domain_snapshot() == before


@pytest.mark.parametrize("key", ["events", "events.space_insights"])
def test_organization_insights_native_staff_device_never_acquires_governance(key):
    space, native, _, rows = world(True)
    name, args = "events-programme-admin-organization-insights", {"pk": rows["programme"].organization_id}
    before = domain_snapshot()
    for state in ("on", "off", "restored"):
        if state == "off":
            field, original = disable(space, key)
        elif state == "restored":
            restore(space, field, original)
        with no_domain_writes():
            exact(send(native, name, args, method="get"), 403, "permission_denied")
        assert domain_snapshot() == before  # 494/524, native organization governance remains web-only
