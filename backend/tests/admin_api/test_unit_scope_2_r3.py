"""unit-scope-2 round 3: typed addresses, other units' jobs and returning people (F1, F3, F5, F9, F11, F12)."""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.admin_api.bulk_import_members_apply import apply_members
from apps.machines.models import MachineUsageEntry
from apps.makerspaces.membership_admission import approve_request, claim_invitation
from apps.makerspaces.membership_legacy import invite_membership
from apps.makerspaces.models import (
    ImportedMember, MakerspaceMembership, MakerspaceMembershipSettings, MembershipPlan, MembershipRequest,
    MembershipTerm,
)
from apps.makerspaces.person_by_email import person_by_email
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.admin_api.test_member_scope_b15 import World
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_user

db = pytest.mark.django_db(transaction=True)
ADDRESS = "r3-owner@example.test"


class _People:
    """Just enough of a queryset for the database-free cases."""

    def __init__(self, *rows):
        self.rows = list(rows)

    def filter(self, **_kwargs):
        return self

    def order_by(self, *_fields):
        return sorted(self.rows, key=lambda row: (row.is_walk_in, row.pk))


def test_one_address_on_several_people_is_asked_never_guessed():
    account, first, second = NS(pk=9, is_walk_in=False), NS(pk=3, is_walk_in=True), NS(pk=4, is_walk_in=True)
    assert person_by_email(_People(), "a@x", field="f") is None
    assert person_by_email(_People(first), "a@x", field="f") is first
    for people in ((first, account), (first, second)):
        with pytest.raises(ValidationError) as asked:
            person_by_email(_People(*people), "a@x", field="f")
        assert all(str(person.pk) in str(asked.value.detail["f"]) for person in people)


def _owner(name="r3-owner"):
    user = make_user(name, access_status="active")
    type(user).objects.filter(pk=user.pk).update(email=ADDRESS, email_verified_at=timezone.now())
    user.refresh_from_db()
    return user


def _import(world):
    MembershipPlan.objects.create(makerspace=world.space, name="Gold", slug="gold", amount=0)
    ends = (timezone.localdate() + timedelta(days=90)).isoformat()
    apply_members(world.boss, world.space, [{"email": ADDRESS, "plan": "Gold", "ends_on": ends}],
                  {"email": "email", "plan": "plan", "ends_on": "ends_on"})
    return ImportedMember.objects.get(email=ADDRESS)


@db
def test_a_typed_address_leaves_the_owners_invitation_open(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda space: False)
    world = World("r3-typed")
    imported = _import(world)
    create_walk_in_member(world.lead, world.space, display_name="Desk", email=ADDRESS)
    imported.invitation.refresh_from_db()
    assert (imported.invitation.state, imported.invitation.decided_by_id) == ("invited", None)
    owner = _owner()
    membership = claim_invitation(owner, imported.invitation_id)
    assert membership.user_id == owner.pk and MembershipTerm.objects.filter(membership=membership).count() == 1


@db
def test_a_confirmed_address_still_closes_the_persons_own_invitation():
    from apps.makerspaces.membership_activation import _activate_membership
    world = World("r3-own")
    imported, owner = _import(world), _owner()
    role = world.space.roles.get(slug="member")
    _activate_membership(world.boss, world.space, owner, role, source="walk_in")
    imported.invitation.refresh_from_db()
    assert imported.invitation.state == "active"


@db
def test_typed_usage_never_reaches_another_units_job():
    from tests.admin_api.test_member_scope_b15_machines import _lab
    from tests.machines.eta_helpers import job
    lab = _lab("r3-usage")
    machine = lab.machines[0]
    far, near = job(lab, "Out", member=lab.far.user), job(lab, "In", member=lab.near.user)
    for row in (far, near):
        type(row).objects.filter(pk=row.pk).update(assigned_machine=machine)
    url = reverse("admin-machine-service-printer-typed-manual-usage", args=[lab.space.pk])
    lead, boss = authenticated_client(lab.lead), authenticated_client(lab.staff)

    def post(client, row_id):
        body = {"machine_id": machine.pk, "duration_minutes": 5, "outcome": "success", "service_request_id": row_id}
        return client.post(url, body, format="json")
    outside, missing = post(lead, far.pk), post(lead, 99999999)
    assert outside.status_code == missing.status_code == 404 and outside.json() == missing.json()
    assert not MachineUsageEntry.objects.exists()
    assert post(lead, near.pk).status_code == 201
    assert post(boss, far.pk).status_code == 201
    for route in (url, reverse("admin-machine-usage", args=[machine.pk])):
        query = {"machine_type_id": machine.machine_type_id}
        assert (lead.get(route, query).json()["count"], boss.get(route, query).json()["count"]) == (1, 2), route


@db
def test_a_minor_is_never_recorded_on_a_guessed_person(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda space: False)
    from apps.makerspaces.models import MinorProfile
    world = World("r3-minor")
    for name in ("One", "Two"):
        create_walk_in_member(world.boss, world.space, display_name=name, email=ADDRESS)
    answer = authenticated_client(world.boss).post(
        world.url("admin-minors"), {"user_email": ADDRESS, "declared_under_age": True}, format="json")
    assert answer.status_code == 400 and "user_email" in answer.json()
    assert not MinorProfile.objects.exists()


@db
def test_people_outside_the_unit_answer_like_no_match(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda space: False)
    from apps.makerspaces.models import MinorProfile
    world = World("r3-outside")
    lead, url = authenticated_client(world.lead), world.url("admin-minors")
    ask = lambda email: lead.post(url, {"user_email": email, "declared_under_age": True}, format="json")  # noqa: E731
    for name in ("One", "Two"):  # added by whole-space staff, so in no unit
        create_walk_in_member(world.boss, world.space, display_name=name, email=ADDRESS)
    outside, nobody = ask(ADDRESS), ask("nobody@example.test")
    assert outside.status_code == nobody.status_code == 404 and outside.json() == nobody.json()
    mine = create_walk_in_member(world.lead, world.space, display_name="Mine", email=ADDRESS)
    assert ask(ADDRESS).status_code == 201  # the one person of the unit; nothing says there are others
    assert list(MinorProfile.objects.values_list("user_id", flat=True)) == [mine.user_id]


@db
def test_staff_of_another_unit_answer_like_nobody():
    world = World("r3-reset")
    other = staff_account(world.space, "r3-reset-staff", "inventory_manager")
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    post = lambda client, pk: client.post(reverse("admin-user-reset-password", args=[pk]), {}, format="json")  # noqa: E731
    known, unknown = post(lead, other.pk), post(lead, 99999999)
    assert known.status_code == unknown.status_code == 404 and known.json() == unknown.json()
    refused = post(boss, other.pk)
    assert refused.status_code == 403 and "staff authority" in str(refused.json())


def _save_rules(space, join_mode="approval"):
    MakerspaceMembershipSettings.objects.update_or_create(
        makerspace=space, defaults={"configured": True, "join_mode": join_mode})


def _offers(user):
    listed = authenticated_client(user).get("/api/v1/memberships/invitations").json()["invitations"]
    return [item["auto_activates"] for item in listed]


@db
@pytest.mark.parametrize("configured", [False, True])
@pytest.mark.parametrize("by_staff", [True, False])
def test_an_import_brings_back_a_removed_person_only_when_staff_decide(by_staff, configured):
    world = World(f"r3-back-{by_staff}-{configured}")
    if configured:
        _save_rules(world.space)
    owner = _owner()
    role = world.space.roles.get(slug="member")
    old = MakerspaceMembership.objects.create(makerspace=world.space, user=owner, assigned_role=role, role="custom",
                                              status="revoked", revoked_by=world.boss if by_staff else owner)
    imported = _import(world)
    assert _offers(owner) == [not by_staff]  # told before accepting
    result = claim_invitation(owner, imported.invitation_id)
    old.refresh_from_db()
    if by_staff:
        assert isinstance(result, MembershipRequest) and result.state == "requested" and old.status == "revoked"
        assert not MembershipTerm.objects.filter(membership=old).exists()
        approve_request(world.boss, result, role)
        old.refresh_from_db()
        imported.refresh_from_db()
        assert imported.status == ImportedMember.Status.ACCEPTED and imported.membership_id == old.pk
    assert old.status == "active" and MembershipTerm.objects.filter(membership=old).count() == 1


@db
@pytest.mark.parametrize("join_mode", ["open", "approval", "invite_only", "vouch"])
@pytest.mark.parametrize("referral", [False, True])
def test_an_invitation_accepted_before_the_rules_were_saved_can_be_approved(referral, join_mode):
    world, owner = World(f"r3-early-{referral}-{join_mode}".replace("_", "-")), _owner()
    role = world.space.roles.get(slug="member")
    if referral:  # a referral waits for staff only when they ended the membership before
        MakerspaceMembership.objects.create(makerspace=world.space, user=owner, assigned_role=role, role="custom",
                                            status="revoked", revoked_by=world.boss)
    row = invite_membership(world.boss, world.space, ADDRESS, role)
    MembershipRequest.objects.filter(pk=row.pk).update(auto_activate_on_claim=referral)
    claimed = claim_invitation(owner, row.pk)
    assert isinstance(claimed, MembershipRequest) and claimed.state == "requested"
    _save_rules(world.space, join_mode)
    membership = approve_request(world.boss, claimed, role)
    assert (membership.user_id, membership.status) == (owner.pk, "active")


@db
def test_a_limited_manager_is_not_told_that_an_invitation_is_open_elsewhere():
    world = World("r3-open")
    role = world.space.roles.get(slug="member")
    invite_membership(world.boss, world.space, ADDRESS, role)
    with pytest.raises(ValidationError, match="manages the whole makerspace"):
        invite_membership(world.lead, world.space, ADDRESS, role)
    with pytest.raises(ValidationError, match="open invitation already exists"):
        invite_membership(world.boss, world.space, ADDRESS, role)
