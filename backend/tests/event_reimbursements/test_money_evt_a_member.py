"""MONEY-EVT-A (decision 1226): the member reimbursement routes (receipt files, claim submit/appeal, request
submit/withdraw) over HTTP, on real rows.

Closed: the owner's own object is past the point the route may act on it (a submitted claim for every receipt-file
route and claim-submit; an existing or withdrawn request for request-submit/withdraw). Tenancy: with the event private,
another space's account addressing it and anyone addressing a nonexistent event get one answer (404 not_found, equal
bytes), a participant who does not own the asset or claim gets what a missing asset id gets, signed out is 401, and the
owner's own call (the home control) is not a 404. Refusals re-read the whole domain and must have written nothing.
"""
import pytest
from rest_framework.test import APIClient

from apps.events.models import EventRegistration
from tests.accounts.account_factories import make_staff
from tests.event_reimbursements import mea_closed as closed
from tests.event_reimbursements import mea_support as S
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.route_support_cx11b_g5 import foreign_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_event_reimbursements]

CLOSED = [
    ("member-event-reimbursement-claim-submit", "POST"), ("member-event-receipt-file-create", "POST"),
    ("member-event-receipt-file-detail", "DELETE"), ("member-event-receipt-file-complete", "POST"),
    ("member-event-reimbursement-request-submit", "POST"), ("member-event-reimbursement-request-withdraw", "POST"),
]
TENANCY = CLOSED + [("member-event-reimbursement-claim-appeal", "POST")]
ASSET = {"member-event-receipt-file-detail", "member-event-receipt-file-complete"}
STATUS = {"member-event-receipt-file-create": 201, "member-event-receipt-file-complete": 202}


@pytest.mark.parametrize("name,method", CLOSED)
def test_member_route_closed_state_refuses_exactly_and_writes_nothing(name, method, make_world, monkeypatch):
    client, url, body, expected = closed.member_closed(name, method, make_world, monkeypatch)
    S.refused(client, url, body, expected, method=method)


@pytest.mark.parametrize("name,method", TENANCY)
def test_member_route_tenancy_foreign_equals_missing_with_home_control(name, method, make_world, monkeypatch):
    w, space, owner, objects, url, body = S.build(name, method, make_world, monkeypatch)
    w.event.is_public = False
    w.event.save(update_fields=["is_public"])
    missing = S.swap(url, name, pk=S.MISSING)
    S.refused(APIClient(), url, body, (401, "not_authenticated"), method=method)
    outsider = foreign_client(False)
    foreign = S.refused(outsider, url, body, (404, "not_found"), method=method)
    nobody = S.refused(outsider, missing, body, (404, "not_found"), method=method)
    S.same_answer(foreign, nobody)
    if name in ASSET:
        # A participant of this event who does not own the receipt: its id is another member's, like a missing one.
        other = make_staff(space, username="mea-other-participant")
        EventRegistration.objects.create(event=w.event, member=other, status="registered", name="Other participant")
        client = client_for(other, space, False)
        theirs = S.refused(client, url, body, (404, "not_found"), method=method)
        none = S.refused(client, S.swap(url, name, asset_id=S.MISSING), body, (404, "not_found"), method=method)
        S.same_answer(theirs, none)
    S.accepted(owner, url, body, STATUS.get(name, 200), method=method)


def test_request_submit_live_creates_the_request_once_with_exact_audit(make_world, monkeypatch):
    from apps.event_reimbursements.models import GrantRequest
    w, space, owner, objects, url, body = S.build("member-event-reimbursement-request-submit", "POST", make_world,
                                                    monkeypatch)
    assert not GrantRequest.objects.filter(event=w.event).exists()
    before = S.actions()
    response = S.accepted(owner, url, body, 200)
    assert S.actions()[len(before):] == ["event.reimbursement.requested"] + ["notification.intent_created"] * 3
    row = GrantRequest.objects.get(event=w.event, member=w.owner)
    assert (row.state, row.kind, row.estimated_total_minor, row.currency) == ("requested", "participant", 10000, "INR")
    assert response.data["id"] == row.pk
