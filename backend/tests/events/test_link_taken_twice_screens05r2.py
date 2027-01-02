"""screens-05-r2 F4: whoever took a place through a link may ask again; the answer to the first try can be lost."""
import secrets

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventRegistration
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import verified
from tests.events.test_member_tickets_ef2 import _claim_world
from tests.events.test_transfer_cancel_screens05r2 import offered  # noqa: F401 (fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def _twice(url, taker, action):
    client, stranger = client_for(taker), client_for(verified("stranger"))
    assert client.get(url).data["registration_id"] is None
    first = client.post(url, {}, format="json")
    assert first.status_code == 201, first.data
    before = AuditLog.objects.filter(action=action).count()  # the buyer's own seat of the same order is in here too
    assert before
    again, page = client.post(url, {}, format="json"), client.get(url)
    assert (again.status_code, again.data) == (201, first.data)
    assert (page.status_code, page.data["registration_id"], page.data["email_matches"]) == (200, first.data["registration_id"], True)
    assert AuditLog.objects.filter(action=action).count() == before  # nothing happened a second time
    for answer in (stranger.get(url), stranger.post(url, {}, format="json")):
        assert (answer.status_code, answer.data["code"]) == (404, "claim_invalid")
    return EventRegistration.objects.get(pk=first.data["registration_id"])


def test_an_accepted_ticket_answers_its_taker_again_until_they_pass_it_on(offered):  # noqa: F811
    row = _twice(offered["accept"], offered["friend"], "event.ticket_transferred")
    EventRegistration.objects.filter(pk=row.pk).update(member=verified("next-holder"))
    assert client_for(offered["friend"]).post(offered["accept"], {}, format="json").data["code"] == "claim_invalid"


def test_a_claimed_seat_answers_its_taker_again(django_capture_on_commit_callbacks):
    friend, token, _seat = _claim_world(django_capture_on_commit_callbacks)
    _twice(reverse("member-ticket-claim", kwargs={"token": token}), friend, "event.seat_claimed")


def test_an_unknown_link_is_still_refused():
    url = reverse("member-ticket-claim", kwargs={"token": secrets.token_urlsafe(16)})
    assert client_for(verified("nobody")).post(url, {}, format="json").data["code"] == "claim_invalid"
