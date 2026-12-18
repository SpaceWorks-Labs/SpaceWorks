"""A22 regression (decision 1044): the queue serialises the private registration name, so it must publish admission.

Before the fix a queue with rows answered 500 ``events_admission_required``: the view never ran the
``event_authority.require`` check whose pass publishes the request's private-read admission.
"""
import pytest
from django.urls import reverse

from tests.events.collab_helpers import client_for
from tests.events.manual_grant_fixture import create_manual_grant
from tests.events.orders_helpers import l6_space, make_staff, verified
from tests.events.test_registration_queue_a22 import _event, _registration, _url

pytestmark = pytest.mark.django_db


def test_grant_holder_sees_only_granted_event_rows_and_staff_sees_all_without_a_500():
    space = l6_space("queue-admit")
    first, second, other = _event(space, "One"), _event(space, "Two", days=3), _event(space, "Three", days=4)
    holder = verified("queue-admit-holder")
    for event in (first, second):
        create_manual_grant(event=event, makerspace=space, user=holder, permissions=["manage_registrations"])
    rows = [_registration(first, "ana", "pending_approval"), _registration(second, "ben", "waitlisted")]
    hidden = _registration(other, "cy", "pending_approval")
    mine = client_for(holder).get(_url(space))
    assert mine.status_code == 200, mine.content
    assert [r["id"] for r in mine.json()["results"]] == [r.pk for r in rows]
    assert [r["name"] for r in mine.json()["results"]] == ["ana", "ben"]
    staff = client_for(make_staff(space, "queue-admit-mgr")).get(_url(space))
    assert staff.status_code == 200, staff.content
    assert [r["id"] for r in staff.json()["results"]] == [r.pk for r in rows] + [hidden.pk]
