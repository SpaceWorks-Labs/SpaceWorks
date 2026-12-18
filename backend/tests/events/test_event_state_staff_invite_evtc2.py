"""EVT-GAP-C2: redeeming an event staff invite (event-staff-invite-redeem) by event state (decision 1172).

`services_staff_grants.redeem_invite` reads the token digest, the invite expiry, revocation and the redeeming account, never
`Event.status`, so a published, a cancelled and a completed event all turn the invite into the same grant and mark it used.
A second redemption of the same token is then 404 on every state.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventStaffGrant
from tests.events.collab_helpers import client_for
from tests.events.test_staff_grant_invites import invite_fixture

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_redeeming_an_invite_creates_the_grant_in_every_event_state(status):
    space, manager, user, event, invite, token = invite_fixture()
    event.status = status
    event.save(update_fields=["status"])
    client = client_for(user)
    url = reverse("event-staff-invite-redeem")
    response = client.post(url, {"token": token}, format="json")
    assert response.status_code == 200, response.data
    assert (response.data["event"], response.data["user"], response.data["permissions"], response.data["granted_by"]) == (
        event.pk, user.pk, ["check_in"], manager.pk)
    invite.refresh_from_db()
    assert (invite.redeemed_by_id, invite.redeemed_at is not None) == (user.pk, True)
    grant = EventStaffGrant.objects.get(event=event, user=user)
    assert (grant.pk, grant.revoked_at) == (response.data["id"], None)
    assert AuditLog.objects.filter(makerspace=space, action="event.staff_grant_invite_redeemed").count() == 1
    again = client.post(url, {"token": token}, format="json")
    assert (again.status_code, again.data["code"]) == (404, "not_found"), again.data
    assert EventStaffGrant.objects.filter(event=event, user=user).count() == 1
