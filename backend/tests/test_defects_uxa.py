"""DEFECTS-UXA B2-B6: the response fields and typed codes the UX-A screens need."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events import services
from apps.events.models import EventTicketType
from apps.hardware_requests import workflow
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.hardware_requests.workflow_errors import KitCountError, RequestValidationError
from tests.events.collab_helpers import client_for, make_staff
from tests.events.ticketing_helpers import account, event_space, open_event, public_url, signup
from tests.kit_helpers import BOX_KEY, PRODUCT_KEY, kit_setup
from tests.l18_local.helpers import CODE, fixed_code, give_url, setup
from tests.return_helpers import make_issue_evidence

pytestmark = pytest.mark.django_db


def test_b2_gift_link_carries_the_pending_offline_claim(monkeypatch):
    fixed_code(monkeypatch)
    space, _manager, _donor = setup("duxa-b2", "billing.offline_claims")
    public = APIClient()
    public.post(f"/api/v1/public/{space.slug}/donations/email-code", {"donor_email": "c@example.test"}, format="json")
    made = public.post(give_url(space), {"amount": "150", "donor_name": "Cara", "donor_email": "c@example.test",
                                         "email_code": CODE}, format="json")
    token = made.json()["status_token"]
    link = f"/api/v1/public/donation-links/{token}"
    before = APIClient().get(link).json()["offline"]
    assert before["claim"] is None and before["claimable"] is True
    claimed = APIClient().post(f"{link}/claim", {"reference": "UTR000111222",
                                                 "paid_on": timezone.localdate().isoformat()}, format="json")
    assert claimed.status_code == 201
    after = APIClient().get(link).json()["offline"]
    assert after["claim"]["status"] == "submitted" and after["claim"]["reference"] == "UTR000111222"
    assert after["claimable"] is False


def test_b3_member_ticket_exposes_the_held_ticket_type_id():
    space = event_space("duxa-b3")
    staff, owner = make_staff(space), account("duxa-b3-owner")
    event = open_event(space)
    ticket = EventTicketType.objects.create(makerspace=space, event=event, name="Standard", amount=0, capacity=5)
    row = services.register(event, member=owner, actor=staff, staff_registration=True, ticket_type_id=ticket.pk)
    response = client_for(owner).get(f"/api/v1/member/makerspaces/{space.pk}/event-registrations/{row.pk}/ticket/")
    assert response.status_code == 200 and response.data["ticket_type_id"] == ticket.pk


def test_b4_public_bookable_space_exposes_the_space_time_zone():
    from apps.bookings.models import BookableSpace
    from apps.makerspaces.models import Makerspace

    space = Makerspace.objects.create(name="Tz", slug="duxa-b4", timezone="Asia/Kolkata")
    BookableSpace.objects.create(makerspace=space, name="Studio", is_public=True, is_active=True)
    body = APIClient().get(f"/api/v1/public/{space.slug}/spaces/")
    assert body.status_code == 200, body.content
    rows = body.json()["results"] if isinstance(body.json(), dict) else body.json()
    assert rows[0]["timezone"] == "Asia/Kolkata"


def test_b5_registration_returns_its_id():
    space = event_space("duxa-b5")
    event = open_event(space)
    attendee = account("duxa-b5-attendee")
    response = signup(event, attendee)
    assert response.status_code == 201, response.content
    from apps.events.models import EventRegistration
    assert response.json()["registration_id"] == EventRegistration.objects.get(event=event, member=attendee).pk
    assert response.json()["status"] == "registered"
    assert public_url(event)


@pytest.mark.parametrize("counts,code", [
    ([], "kit_checklist_required"),
    ([{"key": BOX_KEY, "present": 1}], "kit_count_mismatch"),
    ([{"key": PRODUCT_KEY, "present": 12}, {"key": PRODUCT_KEY, "present": 12}], "kit_count_mismatch"),
    ([{"key": PRODUCT_KEY, "present": 13}], "kit_count_out_of_range"),
])
def test_b6_kit_count_refusal_carries_a_typed_code_and_keeps_its_message(counts, code):
    data = kit_setup("duxa-b6")
    data.request = workflow.assign_box(data.actor, data.request, data.box.code)
    with pytest.raises(KitCountError) as caught:
        workflow.issue_request(data.actor, data.request, make_issue_evidence(data.space, data.actor).pk,
                               kit_checklist=counts)
    assert isinstance(caught.value, RequestValidationError) and caught.value.code == code
    response = workflow_exception_handler(caught.value, {})
    assert response.status_code == 400 and response.data == {"detail": str(caught.value), "code": code}
    assert response.data["detail"]


def test_b6_other_validation_errors_keep_the_generic_code():
    response = workflow_exception_handler(RequestValidationError("Nope."), {})
    assert response.data == {"detail": "Nope.", "code": "validation_error"}
