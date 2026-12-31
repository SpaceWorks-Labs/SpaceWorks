"""The routes with a tie or an offer of their own answer unknown, archived and unrelated spaces alike."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.models import EventSpeaker
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.models_loans import LoanWaitlistEntry
from apps.maintenance.models import Incident
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.payments.donations.models import Donation
from tests.accounts.ua1_helpers import merged_shell
from tests.events.checkin_helpers import make_event, register
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes import MISSING, _answer, _borrower, _charged, _organization_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client, make_product, make_user

pytestmark = pytest.mark.django_db
LEND = "hardware_requests:"
#: name, method, further path numbers, body
CLOSED = [
    ("member-incidents", "get", (), None),
    ("member-incidents", "post", (), {"title": "Smoke"}),
    ("member-incidents", "post", (), {}),
    ("member-referrals", "post", (), {"invite_email": "someone@example.org"}),
    ("member-referrals", "post", (), {}),
    ("member-event-history", "get", (), None),
    ("member-supervised-sessions", "get", (), None),
    ("member-event-equipment", "get", (1,), None),
    ("member-guest-pass-wallet", "post", (1, "google"), {}),
    ("events-programme-member-certificates", "get", (), None),
    ("events-programme-member-certificate-approvals", "get", (), None),
    ("events-programme-member-certificate-approve", "post", (1,), {}),
    ("member-pledge", "post", (1,), {}),
    ("member-donation-tax-receipt", "get", (1,), None),
]
OFFERED = [
    (LEND + "member-borrowing-history", "get", (), None),
    (LEND + "member-loan-waitlist", "get", (), None),
    (LEND + "member-loan-waitlist", "post", (), {"product_id": 1}),
    (LEND + "member-loan-waitlist", "post", (), {}),
    ("member-orders", "get", (), None),
    ("member-event-order-quote", "post", (1,), {}),
    ("member-event-orders", "post", (1,), {}),
    ("member-donations", "get", (), None),
    ("member-pledges", "get", (), None),
]


def _space(slug, *, on=True, public=True):
    space = live_space(slug, MODULE_KEYS if on else ())
    if not on:
        space.enabled_features = []
    space.public_site_enabled = space.public_inventory_enabled = public
    space.save()
    return space


def _alike(client, route, spaces):
    name, method, numbers, body = route
    unknown = _answer(client, name, method, MISSING, numbers, body)
    assert unknown[0] == 404
    for space in spaces:
        assert _answer(client, name, method, space.pk, numbers, body) == unknown


def _archived(slug):
    space = _space(slug)
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    return space


@pytest.mark.parametrize("route", CLOSED)
def test_a_stranger_gets_one_answer_even_from_a_public_space(route):
    client = authenticated_client(user("rel2-stranger"))
    _alike(client, route, [_space("rel2-on"), _space("rel2-off", on=False), _archived("rel2-archived")])


@pytest.mark.parametrize("route", OFFERED)
def test_a_stranger_gets_one_answer_where_nothing_is_offered_in_public(route):
    client = authenticated_client(user("rel2-stranger"))
    _alike(client, route, [_space("rel2-on", public=False), _space("rel2-off", on=False, public=False),
                           _archived("rel2-archived")])


@pytest.mark.parametrize("name", [LEND + "member-borrowing-history", LEND + "member-loan-waitlist", "member-orders",
                                  "member-donations", "member-pledges"])
def test_a_newcomer_reads_an_empty_list_where_the_space_offers_it_in_public(name):
    client = authenticated_client(user("rel2-newcomer"))
    assert _answer(client, name, "get", _space("rel2-public").pk)[0] == 200


def test_the_buyer_of_a_public_event_needs_no_public_site():
    space = _space("rel2-link", public=False)
    client = authenticated_client(user("rel2-buyer"))
    assert _answer(client, "member-orders", "get", space.pk)[0] == 404
    event = make_event(space)
    assert _answer(client, "member-orders", "get", space.pk)[0] == 200
    assert _answer(client, "member-event-order-quote", "post", space.pk, (event.pk,), {})[0] != 404


@pytest.mark.parametrize("name, method, numbers", [("member-orders", "get", ()), ("member-event-order-quote", "post", (1,))])
def test_the_ticket_routes_ask_a_stranger_as_much_for_every_space(name, method, numbers):
    spaces = [_space("rel2-cost", public=False), _space("rel2-cost-off", on=False, public=False),
              _archived("rel2-cost-archived")]
    client = authenticated_client(user("rel2-cost-stranger"))
    asked = []
    for number in (MISSING, MISSING, *(space.pk for space in spaces)):  # the first call fills the caches
        with CaptureQueriesContext(connection) as queries:
            assert _answer(client, name, method, number, numbers, {} if method == "post" else None)[0] == 404
        asked.append(len(queries))
    assert len(set(asked[1:])) == 1, asked


def _reporter(space, person):
    Incident.objects.create(makerspace=space, reporter=person, title="Mine", occurred_at=timezone.now())


def _speaker(space, person):
    EventSpeaker.objects.create(makerspace=space, event=make_event(space, is_public=False), user=person, display_name="Pat")


def _waiting(space, person):
    LoanWaitlistEntry.objects.create(makerspace=space, product=make_product(space), user=person, quantity=1)


def _merged_borrower(space, person):
    earlier = user("rel2-earlier")
    HardwareRequest.objects.create(makerspace=space, requester=earlier, requester_username=earlier.username,
                                   status=HardwareRequest.Status.RETURNED)
    merged_shell(earlier, person)


def _joint_guest(space, person):
    row = register(make_event(_space("rel2-host")), person)
    type(row).objects.filter(pk=row.pk).update(registered_via_makerspace=space)


def _volunteer(space, person):
    EventRoleAssignment.objects.create(makerspace=space, event=make_event(space, is_public=False), member=person,
                                       role="volunteer", state="approved")


def _giver(space, person):
    Donation.objects.create(makerspace=space, donor=person, donor_name="Pat", amount="10.00", currency="inr", created_by=person)


@pytest.mark.parametrize("name, tie", [
    ("member-incidents", _reporter), ("member-event-history", _speaker), (LEND + "member-loan-waitlist", _waiting),
    ("member-donations", _giver), (LEND + "member-borrowing-history", _merged_borrower),
    ("member-event-history", _joint_guest), ("events-programme-member-certificates", _volunteer)])
def test_an_own_row_of_the_route_lets_its_owner_in(name, tie):
    space, other = _space("rel2-own", public=False), _space("rel2-other", public=False)
    person = user("rel2-owner")
    tie(space, person)
    client = authenticated_client(person)
    assert _answer(client, name, "get", space.pk)[0] == 200
    assert _answer(client, name, "get", other.pk) == _answer(client, name, "get", MISSING)


@pytest.mark.parametrize("tie", [_charged, _borrower, _organization_staff, lambda space, person, manager: known_here(space, person)])
def test_people_with_a_shared_tie_keep_their_answers(tie):
    space = _space("rel2-tied", public=False)
    person = user("rel2-person")
    tie(space, person, None)
    client = authenticated_client(person)
    for name in ("member-incidents", "member-supervised-sessions", "member-orders"):
        assert _answer(client, name, "get", space.pk)[0] == 200, name
    # A former member keeps the refusal they had before; everybody else reads their own list.
    former = MakerspaceMembership.objects.filter(makerspace=space, user=person, status="revoked").exists()
    assert _answer(client, LEND + "member-borrowing-history", "get", space.pk)[0] == (403 if former else 200)
    # Not theirs to do, but no "not found": they know the space.
    assert _answer(client, "member-referrals", "post", space.pk, (), {"invite_email": "a@example.org"})[0] == 403


def test_a_public_event_of_an_archived_space_is_gone_for_an_outsider():
    space = _archived("rel2-refunds")
    event = make_event(space)
    client = authenticated_client(user("rel2-refunds-outsider"))
    absent = _answer(client, "member-event-reimbursement", "get", space.pk, (MISSING,))
    assert absent[0] == 404 and _answer(client, "member-event-reimbursement", "get", space.pk, (event.pk,)) == absent


def test_a_platform_account_gets_one_answer_for_every_space():
    space = _space("rel2-platform")
    client = authenticated_client(make_user("rel2-platform-admin", role="superadmin"))
    for name in ("member-incidents", "member-supervised-sessions"):
        refused = _answer(client, name, "get", space.pk)
        assert refused[0] == 403 and refused == _answer(client, name, "get", MISSING), name
