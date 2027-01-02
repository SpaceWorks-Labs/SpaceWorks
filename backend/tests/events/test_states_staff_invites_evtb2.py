"""EVT-GAP-B2 states, tenancy cells for event and series staff invites (decisions 1123, 1150, 1172).

Create (POST /staff-invites/) and revoke (POST /event-staff-invites/<pk>/revoke/) read the issuer's authority and the
invite row, never `Event.status`/`EventSeries.status`, so a published, a cancelled and a completed event or series all
issue and revoke an invite with the same exact effect. A foreign makerspace's staff gets the same 404 `not_found` for a
real invite as for a missing id and the invite stays live. The routes demand a recent re-authentication.
"""
from datetime import time

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import services_staff_grants as services
from apps.events.models import Event, EventSeries, EventStaffGrantInvite
from tests.account_split.sweep_g2_helpers import staff_user
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.events.staff_grant_helpers import grant_fixture
from tests.events.ticketing_helpers import event_space
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
STATES = ["published", "cancelled", "completed"]


def _client(user):
    client = APIClient()
    force_recent_authenticate(client, user)
    return client


def _target(kind, space, event, status):
    if kind == "event":
        Event.objects.filter(pk=event.pk).update(status=status)
        return Event.objects.get(pk=event.pk), "admin-event-staff-invites"
    series = EventSeries.objects.create(
        makerspace=space, title="Season", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, status=status)
    return series, "admin-series-staff-invites"


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("kind", ["event", "series"])
def test_staff_invite_is_issued_and_revoked_in_every_state(kind, status):
    space, manager, _user, event, grant = grant_fixture()
    grant.delete()
    target, route = _target(kind, space, event, status)
    client = _client(manager)
    created = client.post(reverse(route, args=[target.pk]), {"permissions": ["check_in"]}, format="json")
    assert created.status_code == 201 and len(created.data["token"]) > 20, created.data
    invite = EventStaffGrantInvite.objects.get(pk=created.data["id"])
    assert (invite.permissions, invite.created_by_id, invite.revoked_at, invite.redeemed_at) == (["check_in"], manager.pk, None, None)
    assert (invite.event_id, invite.series_id) == ((target.pk, None) if kind == "event" else (None, target.pk))
    assert AuditLog.objects.filter(makerspace=space, action="event.staff_grant_invited").count() == 1
    revoked = client.post(reverse("admin-event-staff-invite-revoke", args=[invite.pk]), {}, format="json")
    assert revoked.status_code == 200, revoked.data
    invite.refresh_from_db()
    assert invite.revoked_at is not None


@pytest.mark.parametrize("kind", ["event", "series"])
def test_a_foreign_staff_invite_revoke_answers_exactly_like_a_missing_id(kind):
    space, manager, _user, event, grant = grant_fixture()
    grant.delete()
    target, _route = _target(kind, space, event, "published")
    invite, _token = services.create_invite(target, actor=manager, permissions=["check_in"])
    foreign = _client(staff_user(event_space("evtb2-invite-foreign"), "evtb2-invite-foreign"))
    real = foreign.post(reverse("admin-event-staff-invite-revoke", args=[invite.pk]), {}, format="json")
    missing = foreign.post(reverse("admin-event-staff-invite-revoke", args=[999999991]), {}, format="json")
    assert (real.status_code, real.data["code"]) == (missing.status_code, missing.data["code"]) == (404, "not_found")
    assert str(real.data["detail"]) == str(missing.data["detail"]) == "Not found."  # decision 1236: the handler rewrites the stock lookup-miss text to the bare body
    invite.refresh_from_db()
    assert invite.revoked_at is None


@pytest.mark.parametrize("kind", ["event", "series"])
def test_a_foreign_staff_invite_create_answers_exactly_like_a_missing_target(kind):
    space, _manager, _user, event, grant = grant_fixture()
    grant.delete()
    target, route = _target(kind, space, event, "published")
    foreign = _client(staff_user(event_space("evtb2-invite-create-foreign"), "evtb2-invite-create-foreign"))
    body = {"permissions": ["check_in"]}
    real = foreign.post(reverse(route, args=[target.pk]), body, format="json")
    missing = foreign.post(reverse(route, args=[999999991]), body, format="json")
    assert (real.status_code, real.data["code"]) == (missing.status_code, missing.data["code"]) == (404, "not_found")
    assert str(real.data["detail"]) == str(missing.data["detail"])  # one message for a real foreign target and a missing id
    assert not EventStaffGrantInvite.objects.exists()
