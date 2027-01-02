"""Member routes answer an unknown, an archived and an unrelated space alike, and everybody with business there gets in."""
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces import guardian_link
from apps.makerspaces.guest_pass_invites import invite_key
from apps.makerspaces.models import (
    GuestPass, GuestPassInvite, MakerspaceMembership, MembershipRequest, MinorProfile, VolunteerHourEntry,
)
from apps.organizations.models import OrganizationMakerspace
from tests.account_split.p1_helpers import staff
from tests.events.checkin_helpers import make_event, register
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.l4_helpers import features_on, space_with_manager
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.organizations.test_org_authority import grant, link, make_organization
from tests.payments.test_borrower_charge_visibility import _loan_deposit
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db
MISSING = 2147483647
GUEST = {"email": "someone@example.org"}
HOURS = {"minutes": 60, "worked_on": "2026-01-05"}
#: name, method, further path numbers, body
ROUTES = [
    ("member-my-usage", "get", (), None),
    ("member-guest-passes", "get", (), None),
    ("member-guest-invitations", "get", (), None),
    ("member-guest-invitation-accept", "post", (1,), {}),
    ("member-guest-pass-waiver", "post", (1,), {}),
    ("member-sponsored-guests", "get", (), None),
    ("member-sponsored-guests", "post", (), GUEST),
    ("member-sponsored-guests", "post", (), {}),
    ("member-sponsored-invites", "get", (), None),
    ("member-sponsored-invite-withdraw", "post", (), GUEST),
    ("member-sponsored-guest-revoke", "post", (1,), {}),
    ("member-guardian-consents", "get", (), None),
    ("member-guardian-consents", "post", (), {"token": "made-up"}),
    ("member-guardian-consents", "post", (), {}),
    ("member-guardian-consent-sign", "post", (1,), {}),
    ("member-guardian-consent-revoke", "post", (1,), {}),
    ("member-guardian-leave", "post", (1,), {}),
    ("member-own-guardian-consent", "get", (), None),
    ("member-volunteer-hours", "get", (), None),
    ("member-volunteer-hours", "post", (), HOURS),
    ("member-volunteer-hours", "post", (), {}),
    ("member-volunteer-credits", "get", (), None),
    ("member-join-prefill", "get", (), None),
]


def _ready(slug):
    space, manager = space_with_manager(slug)
    _on(space)
    return features_on(space, "guest_passes", "minors", "volunteer_credit", "join_funnel"), manager


def _answer(client, name, method, space_id, numbers=(), body=None):
    response = getattr(client, method)(reverse(name, args=[space_id, *numbers]), body, format="json")
    headers = {key.lower(): value for key, value in response.items() if key.lower() != "x-request-id"}
    return response.status_code, response.content, headers


@pytest.mark.parametrize("name, method, numbers, body", ROUTES)
def test_unknown_archived_and_unrelated_spaces_answer_a_stranger_alike(name, method, numbers, body):
    on, _ = _ready("rel-on")
    off, _ = space_with_manager("rel-off")
    archived, _ = _ready("rel-archived")
    type(archived).objects.filter(pk=archived.pk).update(archived_at=timezone.now())
    paused, _ = _ready("rel-paused")
    type(paused).objects.filter(pk=paused.pk).update(lifecycle_state="suspended")
    client = authenticated_client(user("rel-stranger"))
    unknown = _answer(client, name, method, MISSING, numbers, body)
    assert unknown[0] == 404
    for space in (on, off, archived, paused):
        assert _answer(client, name, method, space.pk, numbers, body) == unknown


@pytest.mark.parametrize("name", ["member-my-usage", "member-guest-passes", "member-guardian-consents"])
def test_a_stranger_costs_as_many_questions_as_a_missing_space(name):
    space, _ = _ready("rel-cost")
    archived, _ = _ready("rel-cost-archived")
    paused, _ = _ready("rel-cost-paused")
    type(archived).objects.filter(pk=archived.pk).update(archived_at=timezone.now())
    type(paused).objects.filter(pk=paused.pk).update(lifecycle_state="suspended")
    client = authenticated_client(user("rel-cost-stranger"))
    asked = []
    for pk in (MISSING, MISSING, space.pk, archived.pk, paused.pk):  # the first call fills the caches
        with CaptureQueriesContext(connection) as queries:
            assert _answer(client, name, "get", pk)[0] == 404
        asked.append(len(queries))
    assert len(set(asked[1:])) == 1


@pytest.mark.parametrize("body", [{}, {"reason": 5}, {"reason": "Broken"}])
def test_a_refund_request_is_refused_alike_whatever_it_says(body):
    space, _ = _ready("rel-refund")
    client = authenticated_client(user("rel-refund-stranger"))
    unknown = _answer(client, "member-refund-request", "post", MISSING, (1,), body)
    assert unknown[0] == 403
    assert _answer(client, "member-refund-request", "post", space.pk, (1,), body) == unknown


def _guest_pass(space, holder, **fields):
    now = timezone.now()
    return GuestPass.objects.create(makerspace=space, holder=holder, kind="day", valid_from=now - timedelta(days=3),
                                    valid_until=now - timedelta(days=2), pass_date=(now - timedelta(days=3)).date(), **fields)


def _charged(space, person, manager):
    _loan_deposit(space, person)


def _former(space, person, manager):
    known_here(space, person)


def _guardian(space, person, manager):
    MinorProfile.objects.create(makerspace=space, user=user("rel-child"), declared_under_age=True, guardian_user=person)


def _minor(space, person, manager):
    MinorProfile.objects.create(makerspace=space, user=person, declared_under_age=True)


def _guest(space, person, manager):
    _guest_pass(space, person)


def _sponsor(space, person, manager):
    _guest_pass(space, user("rel-guest"), sponsor=person)


def _applicant(space, person, manager):
    MembershipRequest.objects.create(makerspace=space, user=person, kind="request", state="requested")


def _refused_applicant(space, person, manager):
    MembershipRequest.objects.create(makerspace=space, user=person, kind="request", state="revoked")


def _invited_to_join(space, person, manager):
    MembershipRequest.objects.create(makerspace=space, invite_email=person.email.upper(), kind="invite", state="invited")


def _invited_as_guest(space, person, manager):
    now = timezone.now()
    GuestPassInvite.objects.create(makerspace=space, invited_by=manager, origin="staff", email=person.email,
                                   invite_key=invite_key(space, person.email), day=now.date(),
                                   valid_until=now + timedelta(hours=5))


def _event_guest(space, person, manager):
    register(make_event(space), person)


def _joint_event_guest(space, person, manager):
    host, _ = space_with_manager("rel-host")
    row = register(make_event(host), person)
    type(row).objects.filter(pk=row.pk).update(registered_via_makerspace=space)


def _borrower(space, person, manager):
    HardwareRequest.objects.create(makerspace=space, requester=person, requester_username=person.username,
                                   status=HardwareRequest.Status.RETURNED)


def _helper(space, person, manager):
    VolunteerHourEntry.objects.create(makerspace=space, member=person, minutes=60, worked_on=timezone.now().date())


def _organization_staff(space, person, manager):
    organization = make_organization("rel-org")
    link(organization, space, OrganizationMakerspace.Relationship.MANAGER)
    grant(organization, person, [rbac.Action.EDIT_INVENTORY])


TIES = [_charged, _former, _guardian, _minor, _guest, _sponsor, _applicant, _refused_applicant, _invited_to_join,
        _invited_as_guest, _event_guest, _joint_event_guest, _borrower, _helper, _organization_staff]


@pytest.mark.parametrize("tie", TIES)
def test_a_person_with_one_tie_gets_in_and_only_there(tie):
    space, manager = _ready("rel-tied")
    other, _ = _ready("rel-other")
    person = user("rel-person")
    client = authenticated_client(person)
    assert _answer(client, "member-guest-passes", "get", space.pk)[0] == 404
    tie(space, person, manager)
    for name in ("member-guest-passes", "member-guest-invitations", "member-guardian-consents", "member-volunteer-credits"):
        assert _answer(client, name, "get", space.pk)[0] == 200, name
        assert _answer(client, name, "get", other.pk) == _answer(client, name, "get", MISSING)
    # Their own money when there is some; otherwise the refusal of a space they know, never "not found".
    assert _answer(client, "member-my-usage", "get", space.pk)[0] == (200 if tie is _charged else 403)


def test_staff_without_a_member_row_get_in():
    space, _ = _ready("rel-staff")
    person, _row = staff(space, "rel-staff-only")
    assert not MakerspaceMembership.objects.filter(makerspace=space, user=person).exists()
    assert _answer(authenticated_client(person), "member-guest-passes", "get", space.pk)[0] == 200


def test_an_invitation_to_an_address_nobody_confirmed_opens_nothing():
    space, manager = _ready("rel-unconfirmed")
    person = user("rel-unconfirmed-person", verified=False)
    _invited_as_guest(space, person, manager)
    _invited_to_join(space, person, manager)
    client = authenticated_client(person)
    assert _answer(client, "member-guest-passes", "get", space.pk) == _answer(client, "member-guest-passes", "get", MISSING)


def test_the_holder_of_a_guardian_link_learns_what_is_wrong_with_it():
    space, _ = _ready("rel-link")
    other, _ = _ready("rel-link-other")
    child = _member(space, "rel-link-child")
    profile = MinorProfile.objects.create(makerspace=space, user=child, declared_under_age=True,
                                          guardian_email="pat@example.org")
    body = {"token": guardian_link.make_token(profile)}
    client = authenticated_client(user("rel-link-wrong"))
    assert _answer(client, "member-guardian-consents", "post", space.pk, (), body)[0] == 403
    elsewhere = _answer(client, "member-guardian-consents", "post", other.pk, (), body)
    assert elsewhere == _answer(client, "member-guardian-consents", "post", MISSING, (), body)


def test_a_platform_account_gets_one_answer_for_every_space():
    space, _ = _ready("rel-platform")
    client = authenticated_client(make_user("rel-platform-admin", role="superadmin"))
    refused = _answer(client, "member-guest-passes", "get", space.pk)
    assert refused[0] == 403 and refused == _answer(client, "member-guest-passes", "get", MISSING)
