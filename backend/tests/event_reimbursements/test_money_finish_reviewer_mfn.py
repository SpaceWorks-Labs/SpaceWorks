"""MONEY-FINISH (decision 1233): a reviewer holding ONLY the event's `review_reimbursements` grant, over HTTP.

The reviewer is a member account with no staff track and no finance action. On the seven finance-only reimbursement routes
(`admin_event(..., finance_only=True)`) the grant reaches the event but not the money: exact (403, finance_required), and the
refusal writes nothing. On the screening routes the same grant is admitted past the event gate (claim-review decide mode is
then refused as money by its own check; request-decide and staff-claim reach their workflow). Home control: finance passes
the very same route. `ANSWERS` is what the code gives, recorded per route, never a membership test."""
import pytest

from tests.event_reimbursements import mea_support as S
from tests.events.manual_grant_fixture import create_manual_grant
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_event_reimbursements]

FINANCE_ONLY = (
    "admin-event-reimbursement-attendance-attest", "admin-event-reimbursement-claim-correct-decision",
    "admin-event-reimbursement-claim-extend", "admin-event-reimbursement-crew-pool",
    "admin-event-reimbursement-direct-booking", "admin-event-reimbursement-direct-booking-cancel",
    "admin-event-reimbursement-receipt-override",
)
SUCCESS = {"admin-event-reimbursement-crew-pool": 201, "admin-event-reimbursement-attendance-attest": 201,
           "admin-event-reimbursement-receipt-override": 201}



def _reviewer(w, space):
    user = S.plain_member("mfn-reviewer")
    create_manual_grant(makerspace=space, event=w.event, user=user, permissions=["review_reimbursements"],
                        granted_by=w.manager)
    return client_for(user, space, False)


@pytest.mark.parametrize("name", FINANCE_ONLY)
def test_reviewer_grant_alone_is_refused_on_a_finance_only_route(name, make_world, monkeypatch):
    w, space, manager, objects, url, body = S.build(name, "POST", make_world, monkeypatch)
    reviewer = _reviewer(w, space)
    S.refused(reviewer, url, body, (403, "finance_required"))
    S.accepted(manager, url, body, SUCCESS.get(name, 200))  # home control: finance passes the same route


def test_reviewer_grant_alone_cannot_decide_a_claim_but_can_screen_awards_and_file_staff_claims(make_world, monkeypatch):
    # claim-review in decide mode is money: the grant passes the event gate and is then refused as finance (observed
    # 403 finance_required, nothing written).
    w, space, manager, objects, url, body = S.build("admin-event-reimbursement-claim-review", "POST", make_world, monkeypatch)
    S.refused(_reviewer(w, space), url, body, (403, "finance_required"))
    # request-decide is a screening decision (the award is only offered; the pool is reserved, nothing is paid): the
    # review grant is enough, with the exact audit trail finance gets.
    w, space, manager, objects, url, body = S.build("admin-event-reimbursement-request-decide", "POST", make_world, monkeypatch)
    before = S.actions()
    answer = S.accepted(_reviewer(w, space), url, body, 200)
    assert S.actions()[len(before):] == ["event.reimbursement.request_decided", "notification.intent_created"]
    assert answer.data["state"] == "awarded"
    # staff-claim documents "Host VIEW_FINANCE or the review_reimbursements grant": the grant files the claim (201).
    w, space, manager, objects, url, body = S.build("admin-event-reimbursement-staff-claim", "POST", make_world, monkeypatch)
    answer = S.accepted(_reviewer(w, space), url, body, 201)
    assert answer.data["state"] == "requested"
