"""FIX-W6-A item 3: crew signup and withdraw answer a missing event and a foreign one with the same 404 (decisions 733, 1169)."""
import pytest
from django.urls import reverse

from tests.events.collab_helpers import client_for
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("name,method", [("events-programme-member-crew-signup", "get"),
                                         ("events-programme-member-crew-signup", "post"),
                                         ("events-programme-member-crew-withdraw", "post")])
def test_foreign_and_missing_event_answer_byte_identical_404(name, method):
    foreign = open_event(event_space("fw6a-crew-other"))
    client = client_for(account("fw6a-crew-caller"))
    body = {"crew_role": "", "dietary": "", "notes": "", "show_publicly": False} if name.endswith("signup") and method == "post" else None
    call = getattr(client, method)
    real = call(reverse(name, kwargs={"pk": foreign.pk}), body, format="json")
    gone = call(reverse(name, kwargs={"pk": 99999999}), body, format="json")
    assert real.status_code == gone.status_code == 404
    assert real.content == gone.content
    assert b"No Event" not in gone.content
