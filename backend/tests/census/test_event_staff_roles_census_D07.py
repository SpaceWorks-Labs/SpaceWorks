"""Role cases for the event staff routes: registrations, cards, orders, claims and mentor help."""
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.events import id_cards
from apps.events.mentoring.models_queue import MentorProfile
from apps.events.models import EventRegistration
from tests.census.role_case_harness_census_D07 import Subject, check_roles
from tests.events.checkin_helpers import make_event
from tests.events.programme.mentoring.helpers import setup_help
from tests.events.test_card_routes_conditions_mod2b import world as card_world
from tests.events.test_collect_at_desk import _pending
from tests.events.test_paid_place_money_back import empty_place  # noqa: F401 - fixture
from tests.encryption.conftest import enabled_encryption
from tests.events.test_registration_answer_edit_v2 import world  # noqa: F401 - fixture
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_events]

# `manage_events` covers every event permission; only the Space Manager and Event Manager hold it.
EVENT_TEAM = frozenset({"space_manager", "event_manager"})
FINANCE = frozenset({"space_manager"})


def _url(name, *args):
    return reverse(name, args=args)


def _card_reissue(request):
    w = card_world("d07-case-reissue")
    id_cards.revoke(w.sm, w.card, "Lost")
    return Subject(w.space, "POST", _url("admin-event-id-card-reissue", w.card.pk), 200)


def _give_back(request):
    _event, _staff, order, seat = request.getfixturevalue("empty_place")()
    url = _url("admin-event-order-seat-give-back", order.pk, seat.pk)
    return Subject(order.makerspace, "POST", url, 200)


@pytest.fixture
def keyed():
    """The answers world keeps a birth date, which needs protected data encrypted."""
    with enabled_encryption():
        yield


def _keyed_world(request):
    request.getfixturevalue("keyed")
    return request.getfixturevalue("world")


def _answers(request):
    space, _event, _member, row = _keyed_world(request)
    return Subject(space, "GET", _url("admin-event-registration-answers", row.pk), 200)


def _private_answers(request):
    space, _event, _member, row = _keyed_world(request)
    return Subject(space, "GET", _url("admin-event-registration-private-answers", row.pk), 200)


def _collect(request):
    event, _staff, registration = _pending()
    return Subject(event.makerspace, "GET", _url("admin-event-registration-collect-payment", registration.pk), 200)


def _requote(request):
    space = live_space("d07-case-requote", MODULE_KEYS)
    member = community_member(space, "quoted").user
    row = EventRegistration.objects.create(
        event=make_event(space), member=member, name="Quoted", email=member.email, phone="1234567890",
        status=EventRegistration.Status.WAITLISTED, quoted_amount="5.00", quoted_currency="ZZZ")
    return Subject(space, "POST", _url("admin-event-registration-requote", row.pk), 200, {"amount": "1.00"})


def _staff_claim(request):
    space = live_space("d07-case-claim", MODULE_KEYS)
    event = make_event(space)
    return Subject(space, "GET", _url("admin-event-reimbursement-staff-claim", event.pk), 200)


def _help_teams(request):
    # The list is for a mentor on shift.  An event manager who is no mentor passes the event check and gets the 404;
    # the on-shift mentor's 200 on the same URL shows that the event itself is not hidden.
    space, event, _users, mentors, roles, _team, _adapter = setup_help(request.getfixturevalue("settings"))
    ended = [{"starts_at": (event.starts_at - timedelta(days=2)).isoformat(),
              "ends_at": (event.starts_at - timedelta(days=1)).isoformat()}]
    MentorProfile.objects.filter(assignment=roles[1]).update(availability=ended)
    people = ((mentors[0], 200, None), (mentors[1], 403, "mentor_off_shift"))
    return Subject(space, "GET", _url("events-programme-admin-help-teams", event.pk), 404, people=people)


CASES = {
    ("admin-event-id-card-reissue", "POST"): (_card_reissue, EVENT_TEAM, {}),
    ("admin-event-order-seat-give-back", "POST"): (_give_back, EVENT_TEAM, {}),
    ("admin-event-registration-answers", "GET"): (_answers, EVENT_TEAM, {}),
    ("admin-event-registration-private-answers", "GET"): (
        _private_answers, FINANCE, {"denied": (403, "finance_required")}),
    ("admin-event-registration-collect-payment", "GET"): (_collect, EVENT_TEAM, {}),
    ("admin-event-registration-requote", "POST"): (_requote, EVENT_TEAM, {}),
    ("admin-event-reimbursement-staff-claim", "GET"): (_staff_claim, EVENT_TEAM, {}),
    ("events-programme-admin-help-teams", "GET"): (_help_teams, EVENT_TEAM, {}),
}
EVENT_STAFF_ROLE_CASES = set(CASES)


@pytest.mark.parametrize(("route", "verb"), sorted(CASES))
def test_event_staff_route_admits_exactly_its_roles(route, verb, request):
    build, admitted, options = CASES[route, verb]
    subject = build(request)
    assert subject.method == verb
    check_roles(route, subject, admitted, **options)
