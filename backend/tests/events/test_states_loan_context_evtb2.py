"""EVT-GAP-B2 states cells for the request event-context routes (PUT link, DELETE unlink), on a PUBLISHED, a COMPLETED and a
CANCELLED event (decisions 1123, 1150, 1172).

Contract (`loan_context_services`): a CANCELLED or COMPLETED event cannot be NEWLY linked: PUT answers 409 `context_conflict`
"Event is unavailable." and writes no context row. Unlinking reads the context revision, never the event status, so DELETE
answers 200 (revision 2, inactive) in every state. Live proof: test_loan_context_api.py::test_context_cas_stale_unlink_and_no_inventory_mutation.
"""
import pytest

from apps.events.models import Event
from apps.events.models_loan_context import EventLoanContext
from tests.events.test_loan_context_api import setup_context

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]


@pytest.mark.parametrize("status", STATES)
def test_a_request_is_linked_only_to_an_open_event(status):
    _space, req, _product, event, api, url = setup_context()
    Event.objects.filter(pk=event.pk).update(status=status)
    empty = api.get(url)
    body = {"event_id": event.pk, "participant_registration_id": None,
            "expected_generation": empty.data["generation"], "expected_revision": 0}
    response = api.put(url, body, format="json")
    if status == "published":
        assert response.status_code == 200 and response.data["revision"] == 1, response.data
        assert EventLoanContext.objects.get(request=req).event_id == event.pk
    else:
        assert (response.status_code, response.data["code"], str(response.data["detail"])) == (
            409, "context_conflict", "Event is unavailable."), response.data
        assert not EventLoanContext.objects.filter(request=req).exists()


@pytest.mark.parametrize("status", STATES)
def test_a_request_event_link_is_removed_in_every_event_state(status):
    _space, req, _product, event, api, url = setup_context()
    Event.objects.filter(pk=event.pk).update(status="published")
    empty = api.get(url)
    linked = api.put(url, {"event_id": event.pk, "participant_registration_id": None,
                           "expected_generation": empty.data["generation"], "expected_revision": 0}, format="json")
    assert linked.status_code == 200, linked.data
    Event.objects.filter(pk=event.pk).update(status=status)
    removed = api.delete(url + f"?intended_event_id={event.pk}",
                         {"expected_generation": empty.data["generation"], "expected_revision": 1}, format="json")
    assert removed.status_code == 200 and removed.data["revision"] == 2 and not removed.data["active"], removed.data
