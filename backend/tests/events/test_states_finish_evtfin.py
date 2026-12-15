"""EVT-FINISH states cells (decisions 1123, 1150, 1172, 1224): the routes EVT-GAP-B2 left open, on a PUBLISHED, a
COMPLETED and a CANCELLED event. Every answer below was observed on the real route (efin-3) and is pinned exactly.

* direct-loan event context: the same view as the request context. Linking needs an open event (409 `context_conflict`
  "Event is unavailable." and no row on a closed one); unlinking reads the context revision, so DELETE answers 200 in every state;
* booking link POST: a draft or published event links an existing booking (201); a completed or cancelled event is invisible
  to the decision service (404 `not_found`) and no decision row is written;
* legacy v1 broadcast queue: reads the CAMPAIGN status (draft), never `Event.status`, so it queues in every state (200);
* card-job preview and card jobs: read the cards and the organiser's authority, never `Event.status` (200 / 201 `queued`);
* machine-use cost decision: records the organiser's decision, reads no event status (204 in every state);
* machine-use event PUT: a closed event cannot be NEWLY linked (400 `event_not_linkable`); clearing a link is allowed.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events.models import Event
from apps.events.models_booking_decision import EventBookingDecision
from apps.events.models_loan_context import EventLoanContext
from apps.events.models_machine_use import MachineEventCostApproval, MachineEventLink

pytestmark = pytest.mark.django_db(transaction=True)
STATES = ["published", "completed", "cancelled"]


def _set(event, status):
    Event.objects.filter(pk=event.pk).update(status=status)


def _direct(status):
    from apps.hardware_requests.models import PublicToolLoan
    from tests.events.test_loan_context_api import setup_context
    space, req, product, event, api, _url = setup_context()
    loan = PublicToolLoan.objects.create(makerspace=space, request=req, requester=req.requester, source="admin_direct",
                                         target_type="direct", target_id=req.pk, target_label=product.name)
    _set(event, status)
    return req, event, api, f"/api/v1/admin/makerspace/{space.pk}/direct-loans/{loan.pk}/event-context"


@pytest.mark.parametrize("status", STATES)
def test_a_direct_loan_is_linked_only_to_an_open_event(status):
    req, event, api, url = _direct(status)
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
def test_a_direct_loan_event_link_is_removed_in_every_event_state(status):
    req, event, api, url = _direct("published")
    empty = api.get(url)
    linked = api.put(url, {"event_id": event.pk, "participant_registration_id": None,
                           "expected_generation": empty.data["generation"], "expected_revision": 0}, format="json")
    assert linked.status_code == 200, linked.data
    _set(event, status)
    removed = api.delete(url + f"?intended_event_id={event.pk}",
                         {"expected_generation": empty.data["generation"], "expected_revision": 1}, format="json")
    assert removed.status_code == 200 and removed.data["revision"] == 2 and not removed.data["active"], removed.data


@pytest.mark.parametrize("status", ["draft", *STATES])
def test_an_existing_booking_is_linked_only_to_a_draft_or_published_event(status):
    from apps.bookings import services_bookings
    from tests.encryption.conftest import enabled_encryption
    from tests.events.orders_helpers import l6_space, make_staff
    from tests.payments.test_track3_booking_event_charging import bookable, member_with_phone
    maker = l6_space("efin-link-" + status)
    maker.enabled_modules = sorted(set(maker.enabled_modules) | {"bookings"})
    maker.save(update_fields=["enabled_modules"])
    staff, member = make_staff(maker), member_with_phone("efin-m-" + status, maker)
    start = timezone.now() + timedelta(days=2)
    event = Event.objects.create(makerspace=maker, title="Workshop", starts_at=start,
                                 ends_at=start + timedelta(hours=1), status="draft")
    room = bookable(maker, approval_mode="approve", amount="12.50")
    with enabled_encryption():
        booking = services_bookings.create_booking(room, starts_at=start, ends_at=event.ends_at, member=member, actor=member)
    _set(event, status)
    client = APIClient()
    client.force_authenticate(staff)
    url = reverse("admin-event-booking-link", kwargs={"makerspace_id": maker.pk, "event_id": event.pk})
    gens = maker.loan_context_generations
    with enabled_encryption():
        response = client.post(url, {"operation_id": str(uuid4()), "expected_generation": None, "expected_revision": 0,
            "expected_events_epoch": gens["events"], "expected_bookings_epoch": gens["bookings"],
            "confirm_billing_owner": "booking", "existing_booking_id": booking.pk}, format="json")
    if status in ("draft", "published"):
        assert response.status_code == 201 and response.data["booking_id"] == booking.pk, response.data
        assert EventBookingDecision.objects.get(event=event).booking_id == booking.pk
    else:
        assert (response.status_code, response.data["code"]) == (404, "not_found"), response.data
        assert not EventBookingDecision.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", STATES)
def test_a_legacy_broadcast_draft_is_queued_in_every_event_state(status, monkeypatch):
    from apps.events.services_broadcasts import compose
    from tests.events.collab_helpers import client_for
    from tests.events.lane_d_helpers import fixture
    _space, actor, _user, event, _registration = fixture(monkeypatch)
    campaign = compose(event, actor, subject="Hi", body="Hello", statuses=["registered"])
    _set(event, status)
    response = client_for(actor).post(reverse("admin-event-broadcast-queue", args=[event.pk, campaign.pk]), {}, format="json")
    assert response.status_code == 200 and response.data["status"] == "queued", response.data
    campaign.refresh_from_db()
    assert (campaign.status, campaign.version) == ("queued", 2)


@pytest.mark.parametrize("status", STATES)
def test_card_job_preview_and_bulk_job_apply_in_every_event_state(status):
    from tests.l3_local.helpers import client
    from tests.parity_0120.e_b2.test_prints import _desk
    _space, event, manager, _registration = _desk("efin-bulk-" + status)
    _set(event, status)
    preview = client(manager).post(f"/api/v1/admin/events/{event.pk}/card-jobs/preview", {"roles": ["attendee"]}, format="json")
    job = client(manager).post(f"/api/v1/admin/events/{event.pk}/card-jobs", {"kind": "bulk_per_person"}, format="json")
    if status == "cancelled":
        assert (preview.status_code, preview.json()["code"]) == (404, "not_found")
        assert (job.status_code, job.json()["code"]) == (404, "not_found")
        return
    assert preview.status_code == 200 and preview.json()["total"] == 1, preview.content
    assert job.status_code == 201, job.content
    assert (job.json()["kind"], job.json()["state"], job.json()["total"], job.json()["scope_id"]) == (
        "bulk_per_person", "queued", 1, event.pk)


def _mu_world(slug, status):
    from apps.events import machine_use_services as services
    from tests.events.test_machine_use_342 import features, finish, new_session, world
    w = world(slug)
    features(w.space, {"charges.events"})
    session = new_session(w)
    services.manage(w.staff, session, w.event.pk)
    finish(session)
    link = MachineEventLink.objects.get()
    _set(w.event, status)
    api = APIClient()
    api.force_authenticate(w.staff)
    return w, session, link, api


@pytest.mark.parametrize("status", STATES)
def test_a_machine_use_cost_is_approved_in_every_event_state(status):
    w, _session, link, api = _mu_world("efin-cost-" + status, status)
    url = reverse("admin-event-machine-use-cost", kwargs={"makerspace_id": w.space.pk, "event_id": w.event.pk, "link_id": link.pk})
    response = api.post(url, {"decision": "approved", "note": "Budget"}, format="json")
    assert response.status_code == 204, response.data
    row = MachineEventCostApproval.objects.get(link=link)
    assert (row.decision, row.note) == ("approved", "Budget")


@pytest.mark.parametrize("status", STATES)
def test_a_machine_use_session_is_linked_only_to_an_open_event_and_unlinked_in_every_state(status):
    from apps.events import machine_use_services as services
    from tests.events.test_machine_use_342 import make_event, new_session, world
    w = world("efin-use-" + status)
    session = new_session(w)
    other = make_event(w.space, "Second")
    services.manage(w.staff, session, w.event.pk)
    _set(w.event, status)
    _set(other, status)
    api = APIClient()
    api.force_authenticate(w.staff)
    url = reverse("admin-machine-use-event", kwargs={"makerspace_id": w.space.pk, "kind": "session", "pk": session.pk})
    relink = api.put(url, {"event_id": other.pk}, format="json")
    if status == "published":
        assert relink.status_code == 200 and relink.data["event"]["id"] == other.pk, relink.data
    else:
        assert (relink.status_code, relink.data["code"]) == (400, "event_not_linkable"), relink.data
        assert MachineEventLink.objects.get().event_id == w.event.pk
    cleared = api.put(url, {"event_id": None}, format="json")
    assert cleared.status_code == 200 and cleared.data["event"] is None, cleared.data
    assert not MachineEventLink.objects.exists()
