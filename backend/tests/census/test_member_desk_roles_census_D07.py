"""Role cases for the member, guest, card, setup and activity staff routes, and the walk-in contact link."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.makerspaces.models import GuestPassInvite
from tests.card_designs.flow_cd_world import rich_world
from tests.census.role_case_harness_census_D07 import SPACE_MANAGER, Subject, check_roles
from tests.makerspaces.test_guest_staff_invites_2292 import World
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_tenancy]

MISSING = 987654321
# VIEW_AUDIT or an area reader action; of the staff roles only Handover holds none.
AUDIT_READERS = frozenset({"space_manager", "inventory_manager", "machine_manager", "event_manager",
                           "booking_manager", "shop_manager", "technician", "fundraising"})
# manage_members or issue_direct_loan.
WALK_IN_SENDERS = frozenset({"space_manager", "inventory_manager", "handover"})


def _space(slug):
    return live_space("d07-case-" + slug, MODULE_KEYS)


def _url(name, *args):
    return reverse(name, args=args)


def _activity():
    space = _space("activity")
    return Subject(space, "GET", _url("admin-activity-people", space.pk) + "?q=zz", 200)


def _invitations():
    world = World()
    world.issue(world.elsewhere.email)
    return Subject(world.space, "GET", _url("admin-guest-invitations", world.space.pk), 200)


def _withdraw():
    world = World()
    world.issue(world.elsewhere.email)
    url = _url("admin-guest-invitation-withdraw", world.space.pk, GuestPassInvite.objects.get().pk)
    return Subject(world.space, "POST", url, 204)


def _erase_card():
    w = rich_world("d07-case-erase")
    return Subject(w.space, "POST", _url("admin-id-programme-card-erase", w.pc.pk), 200)


def _areas(method, ok, body=None):
    def build():
        space = _space("areas")
        return Subject(space, method, _url("admin-makerspace-setup-areas", space.pk), ok, body)
    return build


def _member_route(name, method, ok, *extra):
    def build():
        space = _space("privacy")
        person = community_member(space, "subject").user
        return Subject(space, method, _url(name, space.pk, person.pk, *extra), ok)
    return build


def _guardian_link():
    # No such minor record: admitted staff learn that, everyone else is refused first.
    space = _space("guardian")
    return Subject(space, "POST", _url("admin-minor-guardian-link", space.pk, MISSING), 404)


def _smart_questions():
    space = _space("smart")
    return Subject(space, "GET", _url("admin-smart-questions", space.pk), 200)


def _account_link():
    space = _space("walkin")
    return Subject(space, "POST", _url("admin-walk-in-account-link", space.pk, MISSING), 404)


def _contact_confirm():
    # Public by design: the mailed token is the whole authority, whoever presents it.
    space = _space("contact")
    return Subject(space, "POST", _url("auth-walk-in-contact-confirm"), 400, {"token": "never-sent"})


CASES = {
    ("admin-activity-people", "GET"): (_activity, AUDIT_READERS, {}),
    ("admin-guest-invitations", "GET"): (_invitations, SPACE_MANAGER, {}),
    ("admin-guest-invitation-withdraw", "POST"): (_withdraw, SPACE_MANAGER, {}),
    ("admin-id-programme-card-erase", "POST"): (_erase_card, SPACE_MANAGER, {}),
    ("admin-makerspace-setup-areas", "GET"): (_areas("GET", 200), SPACE_MANAGER, {}),
    ("admin-makerspace-setup-areas", "POST"): (_areas("POST", 400, {"areas": ["not-an-area"]}), SPACE_MANAGER, {}),
    ("admin-member-data-export", "GET"): (_member_route("admin-member-data-export", "GET", 200), SPACE_MANAGER, {}),
    ("admin-member-data-export", "POST"): (_member_route("admin-member-data-export", "POST", 400), SPACE_MANAGER, {}),
    ("admin-member-data-export-download", "POST"): (
        _member_route("admin-member-data-export-download", "POST", 404, uuid4()), SPACE_MANAGER, {}),
    ("admin-member-erasure-record", "POST"): (
        _member_route("admin-member-erasure-record", "POST", 400), SPACE_MANAGER, {}),
    ("admin-minor-guardian-link", "POST"): (_guardian_link, SPACE_MANAGER, {}),
    ("admin-smart-questions", "GET"): (_smart_questions, SPACE_MANAGER, {}),
    ("admin-walk-in-account-link", "POST"): (_account_link, WALK_IN_SENDERS, {}),
    ("auth-walk-in-contact-confirm", "POST"): (_contact_confirm, frozenset(), {"public": True}),
}
MEMBER_DESK_ROLE_CASES = set(CASES)


@pytest.mark.parametrize(("route", "verb"), sorted(CASES))
def test_member_desk_route_admits_exactly_its_roles(route, verb):
    build, admitted, options = CASES[route, verb]
    subject = build()
    assert subject.method == verb
    check_roles(route, subject, admitted, **options)
