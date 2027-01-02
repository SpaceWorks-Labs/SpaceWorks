"""backend-B15 (decision 2188): a unit-limited lead never reads or changes another unit's members.

Every case is run by two Space Managers of one space: `lead` is limited to unit IN, `boss` is not limited.
The lead gets the same 404 for an out-of-unit row as for a missing one; the boss sees no change.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces import guest_pass_issue, minors
from apps.makerspaces.membership_invite_links import create_link
from apps.makerspaces.models import (
    CommunityPolicy, GuardianConsent, GuestPass, ImportedMember, InvitationRequest, MakerspaceMembership,
    MembershipErasureRequest, MembershipInviteLink, MembershipPlan,
)
from apps.makerspaces.models_member_units import ImportedMemberUnit, MembershipUnit, MemberUnit, StaffUnitScope
from tests.accounts.account_factories import make_membership
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_j1 import space
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db(transaction=True)

FEATURES = ("units", "unit_scoped_staff", "minors", "guest_passes", "day_passes", "import", "erasure",
            "admission_tools", "titles")


class World:
    def __init__(self, slug):
        self.space = space(slug)
        self.space.enabled_modules = sorted(set(self.space.enabled_modules or []) | {"membership"})
        self.space.save(update_fields=["enabled_modules"])
        features_on(self.space, *FEATURES)
        CommunityPolicy.objects.create(makerspace=self.space, minors_admitted=True)
        self.boss = staff_account(self.space, f"{slug}-boss", "space_manager", email_verified_at=timezone.now())
        self.lead = staff_account(self.space, f"{slug}-lead", "space_manager", email_verified_at=timezone.now())
        self.inside, self.outside = (MemberUnit.objects.create(
            makerspace=self.space, code=code, name=code, slug=code.lower(), path=f"/{code}/")
            for code in ("IN", "OUT"))
        StaffUnitScope.objects.create(
            makerspace=self.space, unit=self.inside,
            membership=MakerspaceMembership.staff_tracks.get(makerspace=self.space, user=self.lead))
        self.near, self.far = self.member(f"{slug}-near", self.inside), self.member(f"{slug}-far", self.outside)

    def member(self, name, unit):
        membership = community_member(self.space, name)
        MembershipUnit.objects.create(makerspace=self.space, membership=membership, unit=unit)
        return membership

    def url(self, name, **kwargs):
        return reverse(name, kwargs={"makerspace_id": self.space.pk, **kwargs})


def _minor(world, membership):
    today = timezone.localdate()
    return minors.record_minor(world.boss, world.space, membership.user,
                               date_of_birth=today.replace(year=today.year - 15, day=1).isoformat())


def test_minors_and_consents_are_limited_to_the_leads_unit():
    world = World("b15-minors")
    minors.publish_terms(world.boss, world.space, "I consent.", "v1")
    mine, theirs = _minor(world, world.near), _minor(world, world.far)
    consent = minors.sign_consent(world.boss, theirs, "Guardian", accepted=True,
                                  method=GuardianConsent.Method.STAFF_RECORDED, now=timezone.now() - timedelta(days=1))
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    listed = lead.get(world.url("admin-minors")).json()
    assert listed["count"] == 1 and [row["id"] for row in listed["results"]] == [mine.pk]
    assert boss.get(world.url("admin-minors")).json()["count"] == 2

    assert lead.post(world.url("admin-minor-clear", profile_id=theirs.pk)).status_code == 404
    history = world.url("admin-minor-consent-record", profile_id=theirs.pk)
    assert lead.get(history).status_code == 404
    assert lead.post(history, {"signed_name": "X", "accepted": True}, format="json").status_code == 404
    revoke = world.url("admin-guardian-consent-revoke", consent_id=consent.pk)
    assert lead.post(revoke).status_code == 404
    consent.refresh_from_db()
    theirs.refresh_from_db()
    assert consent.revoked_at is None and theirs.cleared_at is None
    # Recording a far member, or naming them as a guardian, answers like a missing account.
    record = {"user_id": world.far.user_id, "declared_under_age": True, "guardian_name": "G",
              "guardian_email": "g@example.test"}
    assert lead.post(world.url("admin-minors"), record, format="json").status_code == 404
    fresh = world.member("b15-fresh", world.inside)  # no minor record yet, so only the guardian decides the answer
    record = {"user_id": fresh.user_id, "guardian_user_id": world.far.user_id, "declared_under_age": True}
    assert lead.post(world.url("admin-minors"), record, format="json").status_code == 404
    assert boss.post(revoke).status_code == 200


def test_imported_and_erasure_lists_are_narrowed_and_paged():
    world = World("b15-lists")
    rows = {}
    for key, unit in (("in", world.inside), ("out", world.outside), ("none", None)):
        rows[key] = ImportedMember.objects.create(makerspace=world.space, email=f"{key}@example.test", name=key)
        if unit:
            ImportedMemberUnit.objects.create(makerspace=world.space, imported=rows[key], unit=unit)
    ids = lambda client, name: [row["id"] for row in client.get(world.url(name)).json()["results"]]
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    assert ids(lead, "admin-member-imported") == [rows["in"].pk]
    assert set(ids(boss, "admin-member-imported")) == {row.pk for row in rows.values()}

    pending = MembershipErasureRequest.objects.create(makerspace=world.space, membership=world.near)
    for index in range(24):
        MembershipErasureRequest.objects.create(
            makerspace=world.space, membership=world.member(f"b15-old-{index}", world.inside),
            status=MembershipErasureRequest.Status.WITHDRAWN)
    first = boss.get(world.url("admin-membership-erasure-requests")).json()
    assert first["count"] == 25 and first["results"][0]["id"] == pending.pk and len(first["results"]) == 24
    assert len(boss.get(world.url("admin-membership-erasure-requests"), {"page": 2}).json()["results"]) == 1


def _visitor(world, name, unit):
    """A pass given to a visitor who joined afterwards: a member cannot be given one, and the unit comes with joining."""
    guest = make_user(name, access_status="active")
    row, _ = guest_pass_issue.issue_staff_pass(world.boss, world.space, guest)
    MembershipUnit.objects.create(makerspace=world.space, membership=make_membership(guest, world.space), unit=unit)
    return row


def test_guest_passes_are_narrowed_and_invitation_requests_are_space_wide():
    world = World("b15-guests")
    mine, theirs = _visitor(world, "b15-visitor-in", world.inside), _visitor(world, "b15-visitor-out", world.outside)
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    listed = lead.get(world.url("admin-guest-passes")).json()
    assert [row["id"] for row in listed["results"]] == [mine.pk]
    assert boss.get(world.url("admin-guest-passes")).json()["count"] == 2
    revoke = world.url("admin-guest-pass-revoke", pass_id=theirs.pk)
    assert lead.post(revoke, {"reason": "x"}, format="json").status_code == 404
    assert lead.post(world.url("admin-guest-pass-waiver", pass_id=theirs.pk)).status_code == 404
    theirs.refresh_from_db()
    assert theirs.status != GuestPass.Status.REVOKED
    issue = lead.post(world.url("admin-guest-passes"), {"holder_id": theirs.holder_id}, format="json")
    assert issue.status_code == 404

    applicant = InvitationRequest.objects.create(makerspace=world.space, name="A", email="a@example.test")
    listing = lead.get(world.url("admin-invitation-requests"))
    assert listing.status_code == 403 and listing.json()["code"] == "unit_scope_forbids"
    assert lead.post(reverse("admin-invitation-request-decline", args=[applicant.pk])).status_code == 403
    body = boss.get(world.url("admin-invitation-requests")).json()
    assert (body["count"], body["pending_count"]) == (1, 1)


def test_space_wide_writes_refuse_a_unit_limited_manager():
    world = World("b15-wide")
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Basic")
    lead = authenticated_client(world.lead)
    attempts = (
        lead.post(reverse("admin-membership-plan-archive", args=[plan.pk])),
        lead.put(world.url("admin-makerspace-waiver"), {"clear": True}, format="json"),
        lead.post(world.url("admin-membership-titles"), {"name": "Elder"}, format="json"),
        lead.put(world.url("admin-financial-year"), {"financial_year_start_month": 4}, format="json"),
        lead.patch(world.url("admin-guest-pass-policy"), {"waiver_required_on_site": True}, format="json"),
        lead.post(world.url("admin-day-pass-products"), {"name": "Day"}, format="json"),
        lead.patch(world.url("admin-community-policy"), {"minors_admitted": False}, format="json"),
        lead.post(world.url("admin-guardian-terms"), {"body": "x", "version": "v2"}, format="json"),
    )
    assert [response.status_code for response in attempts] == [403] * len(attempts)
    assert {response.json()["code"] for response in attempts} == {"unit_scope_forbids"}
    plan.refresh_from_db()
    assert plan.archived_at is None
    assert authenticated_client(world.boss).post(
        reverse("admin-membership-plan-archive", args=[plan.pk])).status_code == 200


def test_invite_links_stay_inside_the_leads_unit():
    world = World("b15-links")
    wide, _ = create_link(world.boss, world.space)
    far, _ = create_link(world.boss, world.space, unit_id=world.outside.pk)
    lead = authenticated_client(world.lead)
    url = world.url("admin-membership-invite-links")
    assert lead.post(url, {"max_uses": 1}, format="json").status_code == 403
    created = lead.post(url, {"max_uses": 1, "unit_id": world.inside.pk}, format="json")
    assert created.status_code == 201
    assert [row["id"] for row in lead.get(url).json()] == [created.json()["id"]]
    for link in (wide, far):
        assert lead.post(reverse("admin-membership-invite-link-revoke", args=[link.pk])).status_code == 404
    assert not MembershipInviteLink.objects.filter(revoked_at__isnull=False).exists()
    assert len(authenticated_client(world.boss).get(url).json()) == 3
