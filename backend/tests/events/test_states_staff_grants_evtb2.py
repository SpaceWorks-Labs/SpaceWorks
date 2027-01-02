"""EVT-GAP-B2 states cells for the event staff-grant routes: PATCH /event-staff-grants/<pk>/ and its revoke (decisions 1123,
1150, 1172).

`services_staff_grants.update_permissions` and `revoke_grant` read the issuer's authority and the grant row, never
`Event.status`, so a published, a cancelled and a completed event all take a permission edit and a revoke with the same exact
effect: the manual permissions change (and the grant's authority lapses on revoke), and the revoke writes one `event.staff_grant_manual_revoked` audit row (the row stays, its permissions are emptied). The routes demand a recent re-authentication.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import Event, EventStaffGrant
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.events.staff_grant_helpers import grant_fixture

pytestmark = pytest.mark.django_db
STATES = ["published", "cancelled", "completed"]


def _client(user):
    client = APIClient()
    force_recent_authenticate(client, user)
    return client


@pytest.mark.parametrize("status", STATES)
def test_a_staff_grant_is_edited_and_revoked_in_every_event_state(status):
    space, manager, _user, event, grant = grant_fixture(slug="evtb2-grant-" + status)
    Event.objects.filter(pk=event.pk).update(status=status)
    client = _client(manager)
    edited = client.patch(reverse("admin-event-staff-grant-detail", args=[grant.pk]),
                          {"permissions": ["edit_details", "check_in"]}, format="json")
    assert edited.status_code == 200, edited.data
    grant.refresh_from_db()
    assert sorted(grant.permissions) == ["check_in", "edit_details"] and grant.revoked_at is None
    revoked = client.post(reverse("admin-event-staff-grant-revoke", args=[grant.pk]), {}, format="json")
    assert revoked.status_code == 200, revoked.data
    grant.refresh_from_db()
    assert grant.permissions == [] and EventStaffGrant.objects.filter(pk=grant.pk).count() == 1  # authority lapses; the row stays
    assert AuditLog.objects.filter(makerspace=space, action="event.staff_grant_manual_revoked", target_id=str(grant.pk)).count() == 1
