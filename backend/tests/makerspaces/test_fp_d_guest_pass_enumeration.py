from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.groupings.models_eligibility import EligibilityPolicy
from apps.makerspaces.models import CommunityPolicy, GuardianConsentTerms, GuestPass, GuestPassPolicy, MinorProfile
from tests.makerspaces.guest_invite_help import settle_invites
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
UNKNOWN_EMAIL = "missing-guest@example.test"


@pytest.fixture
def world():
    space = _on(make_space("fp-d-guest"))
    sponsor = _member(space, "fp-d-sponsor")
    guest = user("fp-d-guest")
    return space, sponsor, guest


def invite(space, sponsor, email, **extra):
    answer = authenticated_client(sponsor).post(
        reverse("member-sponsored-guests", args=[space.pk]), {"email": email, **extra}, format="json",
    )
    settle_invites()
    return answer


def assert_same_response(known, unknown, status, code):
    assert (known.status_code, known.data.get("code")) == (status, code)
    assert (unknown.status_code, unknown.data.get("code")) == (status, code)
    assert known.data == unknown.data


def assert_no_issue(space):
    assert not GuestPass.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="membership.guest_pass_issued").exists()


def test_guest_guardian_refusal_and_unknown_email_are_indistinguishable(world):
    space, sponsor, guest = world
    features_on(space, "minors")
    CommunityPolicy.objects.update_or_create(makerspace=space, defaults={"minors_admitted": True})
    MinorProfile.objects.create(makerspace=space, user=guest, declared_under_age=True)
    GuardianConsentTerms.objects.create(makerspace=space, version="1", body="Guardian terms")
    known = invite(space, sponsor, guest.email)
    unknown = invite(space, sponsor, UNKNOWN_EMAIL)
    assert_same_response(known, unknown, 202, None)
    assert_no_issue(space)


def test_sponsor_eligibility_refusal_does_not_depend_on_guest_account(world):
    space, sponsor, guest = world
    EligibilityPolicy.objects.create(makerspace=space, area="guest_pass", rule={"audience": "staff"})
    known = invite(space, sponsor, guest.email)
    unknown = invite(space, sponsor, UNKNOWN_EMAIL)
    assert_same_response(known, unknown, 403, "staff_only")
    assert_no_issue(space)


def test_managed_quota_refusal_does_not_depend_on_guest_account(world, settings):
    space, sponsor, guest = world
    settings.MANAGED_PLANS_ENABLED = True
    settings.PLATFORM_DOMAIN_SUFFIX = ""
    space.resource_limit_overrides = {"guest_passes": 0}
    space.save(update_fields=["resource_limit_overrides"])
    known = invite(space, sponsor, guest.email)
    unknown = invite(space, sponsor, UNKNOWN_EMAIL)
    assert_same_response(known, unknown, 400, "limit_reached")
    assert_no_issue(space)


def test_sponsor_with_the_maximum_guests_gets_the_same_refusal_for_either_email(world):
    space, sponsor, guest = world
    GuestPassPolicy.objects.filter(makerspace=space).update(max_concurrent_guests_per_sponsor=1)
    first = invite(space, sponsor, guest.email)
    assert (first.status_code, first.data.get("code")) == (202, None)
    known = invite(space, sponsor, user("fp-d-guest-at-limit").email)
    unknown = invite(space, sponsor, UNKNOWN_EMAIL)
    assert_same_response(known, unknown, 400, "sponsor_limit")
    assert GuestPass.objects.filter(makerspace=space).count() == 1


def test_eligible_guest_is_issued_a_pass_without_changing_the_generic_response(world):
    space, sponsor, guest = world
    known = invite(space, sponsor, guest.email)
    unknown = invite(space, sponsor, UNKNOWN_EMAIL)
    assert_same_response(known, unknown, 202, None)
    row = GuestPass.objects.get(makerspace=space)
    assert (row.sponsor_id, row.holder_id, row.kind) == (sponsor.pk, guest.pk, GuestPass.Kind.SPONSORED)
    assert AuditLog.objects.filter(makerspace=space, action="membership.guest_pass_issued",
                                   target_id=str(row.pk)).count() == 1


def test_member_of_another_space_cannot_probe_guest_accounts(world):
    space, _, guest = world
    outsider = _member(make_space("fp-d-guest-other"), "fp-d-guest-outsider")
    known = invite(space, outsider, guest.email)
    unknown = invite(space, outsider, UNKNOWN_EMAIL)
    assert_same_response(known, unknown, 403, "sponsor_not_member")
    assert_no_issue(space)


def test_used_operation_id_refuses_another_known_or_unknown_email_identically(world):
    space, sponsor, guest = world
    key = str(uuid4())
    first = invite(space, sponsor, guest.email, operation_id=key)
    assert (first.status_code, first.data.get("code")) == (202, None)
    known = invite(space, sponsor, user("fp-d-other-guest").email, operation_id=key)
    unknown = invite(space, sponsor, UNKNOWN_EMAIL, operation_id=key)
    assert_same_response(known, unknown, 409, "operation_id_reused")
    assert GuestPass.objects.filter(makerspace=space).count() == 1
