"""FIX-W6-A item 5: a member's own ticket is a native use case (decision 1169, recommended option)."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.events.models import EventRegistration
from tests.accounts.account_factories import device_grant
from tests.events.collab_helpers import client_for, make_member
from tests.events.ticketing_helpers import account
from tests.l2_local.helpers import on
from tests.l2_local.test_anonymous_feedback import finished

pytestmark = pytest.mark.django_db


def _native(user, space):
    """A native member session with the space selected (`X-Makerspace-Id`), the case the origin scope must resolve."""
    client = APIClient()
    access, _refresh, _family = issue_device_token_pair(user, device_grant(user))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(space.pk))
    return client


def _world(slug):
    space, _staff, member, event = finished(slug)
    on(space, "events.ticket_designs")
    make_member(space, user=member)
    other = account(f"{slug}-other")
    make_member(space, user=other)
    own = EventRegistration.objects.get(event=event, member=member)
    EventRegistration.objects.filter(pk=own.pk).update(status="registered")  # an attended ticket is "used" (410)
    theirs = EventRegistration.objects.create(event=event, member=other, name="Other", email=other.email,
                                              phone="1234567890", status="registered")
    return space, member, own, theirs


def test_native_member_reads_own_ticket_and_not_anothers():
    space, member, own, theirs = _world("fw6a-nat")
    mine = _native(member, space).get(reverse("member-event-registration-ticket", kwargs={"pk": own.pk}))
    assert mine.status_code == 200, mine.content
    foreign = _native(member, space).get(reverse("member-event-registration-ticket", kwargs={"pk": theirs.pk}))
    missing = _native(member, space).get(reverse("member-event-registration-ticket", kwargs={"pk": 99999999}))
    assert foreign.status_code == 404 and foreign.content == missing.content


def test_browser_session_behaviour_is_unchanged():
    space, member, own, theirs = _world("fw6a-web")
    assert client_for(member).get(reverse("member-event-registration-ticket", kwargs={"pk": own.pk})).status_code == 200
    assert client_for(member).get(reverse("member-event-registration-ticket", kwargs={"pk": theirs.pk})).status_code == 404
