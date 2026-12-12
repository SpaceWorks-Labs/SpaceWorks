"""MONEY-EVT-A (decision 1226): closed state, roles and tenancy of the ten admin reimbursement routes, over HTTP.

Every cell is a real HTTP call on real rows (``reimbursement_world``) with an exact (status, code); a refusal re-reads
the whole domain (rows, children, audit count) and must have written nothing. Roles: signed out 401, staff standing
without finance or review authority 403, a member with no staff standing 404. Tenancy: another space's staff and a
nonexistent event answer the identical bytes, another space's request/claim id answers what a nonexistent id answers,
and the home finance control passes the very same gate (rule 1215: foreign == missing counts only against a home
non-404). Archived/closed means the object's own terminal condition, never a switched-off module.
"""
import pytest
from rest_framework.test import APIClient

from apps.event_reimbursements.models import GrantAward, GrantRequest
from tests.event_reimbursements import mea_closed as closed
from tests.event_reimbursements import mea_support as S
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.route_support_cx11b_g5 import foreign_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_event_reimbursements]

ADMIN = [
    "admin-event-reimbursement-attendance-attest", "admin-event-reimbursement-claim-correct-decision",
    "admin-event-reimbursement-claim-extend", "admin-event-reimbursement-claim-review",
    "admin-event-reimbursement-crew-pool", "admin-event-reimbursement-direct-booking",
    "admin-event-reimbursement-direct-booking-cancel", "admin-event-reimbursement-receipt-override",
    "admin-event-reimbursement-request-decide", "admin-event-reimbursement-staff-claim",
]
# Routes that address a request or claim of the event by id (the others hang off the event alone).
OBJECT_ID = {
    "admin-event-reimbursement-attendance-attest": "claim_id", "admin-event-reimbursement-claim-correct-decision": "claim_id",
    "admin-event-reimbursement-claim-extend": "claim_id", "admin-event-reimbursement-claim-review": "claim_id",
    "admin-event-reimbursement-direct-booking": "request_id", "admin-event-reimbursement-direct-booking-cancel": "request_id",
    "admin-event-reimbursement-receipt-override": "claim_id", "admin-event-reimbursement-request-decide": "request_id",
}
SUCCESS = {"admin-event-reimbursement-crew-pool": 201, "admin-event-reimbursement-staff-claim": 201,
           "admin-event-reimbursement-attendance-attest": 201, "admin-event-reimbursement-receipt-override": 201}


@pytest.mark.parametrize("name", ADMIN)
def test_admin_route_roles_signed_out_standing_without_action_and_no_standing(name, make_world, monkeypatch):
    w, space, manager, objects, url, body = S.build(name, "POST", make_world, monkeypatch)
    booker = staff_account(space, "mea-booker", "booking_manager")
    S.refused(APIClient(), url, body, (401, "not_authenticated"))
    # Staff standing in the event's space without finance or review authority: 403 after the module switches.
    S.refused(client_for(booker, space, False), url, body, (403, "permission_denied"))
    # A signed-in member with no staff track anywhere has no standing on an admin surface.
    S.refused(client_for(S.plain_member("mea-plain"), space, False), url, body, (404, "not_found"))
    # Home control: finance passes the same gate and the command takes effect.
    S.accepted(manager, url, body, SUCCESS.get(name, 200))


@pytest.mark.parametrize("name", ADMIN)
def test_admin_route_tenancy_foreign_event_equals_missing_with_home_control(name, make_world, monkeypatch):
    key = OBJECT_ID.get(name)
    # The other space's world goes first: a claim world freezes the clock, and the home world's session must be the
    # last one issued under it.
    other = S.build(name, "POST", make_world, monkeypatch) if key else None
    w, space, manager, objects, url, body = S.build(name, "POST", make_world, monkeypatch)
    outsider = foreign_client(False, browser_token=True)
    # Another space's staff addressing this event, and anyone addressing a nonexistent event: one uniform answer.
    foreign = S.refused(outsider, url, body, (403, "permission_denied"))
    absent = S.refused(outsider, S.swap(url, name, pk=S.MISSING), body, (403, "permission_denied"))
    S.same_answer(foreign, absent)
    if key:
        # This space's finance addressing ANOTHER space's request or claim gets what a missing id gets.
        other_id = int(S.resolve(other[4]).kwargs[key])
        theirs = S.refused(manager, S.swap(url, name, **{key: other_id}), body, (404, "not_found"))
        nobody = S.refused(manager, S.swap(url, name, **{key: S.MISSING}), body, (404, "not_found"))
        S.same_answer(theirs, nobody)
    S.accepted(manager, url, body, SUCCESS.get(name, 200))


@pytest.mark.parametrize("name", ADMIN)
def test_admin_route_closed_state_refuses_exactly_and_writes_nothing(name, make_world, monkeypatch):
    client, url, body, expected = closed.admin_closed(name, make_world, monkeypatch)
    S.refused(client, url, body, expected, method="POST")


def test_request_decide_live_awards_once_with_exact_audit_and_budget(make_world, monkeypatch):
    w, space, manager, objects, url, body = S.build("admin-event-reimbursement-request-decide", "POST", make_world,
                                                      monkeypatch)
    grant, pool = objects["grant"], objects["pool"]
    before = S.actions()
    response = S.accepted(manager, url, body, 200)
    assert S.actions()[len(before):] == ["event.reimbursement.request_decided", "notification.intent_created"]
    grant.refresh_from_db(); pool.refresh_from_db()
    award = GrantAward.objects.get(request=grant)
    assert (grant.state, award.state, award.amount_minor, award.currency) == ("awarded", "offered", 10000, "INR")
    assert (response.data["award_id"], response.data["pool_version"]) == (award.pk, pool.version)
    assert (pool.total_minor, pool.reserved_minor, pool.committed_minor) == (1000000, 10000, 0)
    assert GrantRequest.objects.filter(event=w.event).count() == 1
