"""unit-scope-2 F2, F4 (decisions 2252, 2253): staff limited to one unit help and add people of that unit only."""
import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.membership_services import approve_request, claim_invitation, invite_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.makerspaces.models_member_units import MembershipRequestUnit, MembershipUnit
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _role(world):
    return world.space.roles.get(slug="member")


def _reset(person, target):
    return authenticated_client(person).post(reverse("admin-user-reset-password", args=[target.pk]), {}, format="json")


def _verified(user):
    user.email, user.email_verified_at = f"{user.username}@example.test", timezone.now()
    user.save(update_fields=["email", "email_verified_at"])
    return user


@pytest.fixture
def mail(monkeypatch):
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)


def test_a_limited_manager_resets_nobody_outside_the_unit(mail):
    world = World("us2-reset")
    near, far = _verified(world.near.user), _verified(world.far.user)
    before = far.password
    missing = authenticated_client(world.lead).post(
        reverse("admin-user-reset-password", args=[99_999_999]), {}, format="json")
    refused = _reset(world.lead, far)
    assert (refused.status_code, refused.json()) == (404, missing.json())
    far.refresh_from_db()
    assert far.password == before
    assert _reset(world.lead, near).status_code == 200
    assert _reset(world.boss, far).status_code == 200


def _unit_of(membership):
    row = MembershipUnit.objects.filter(membership=membership).first()
    return row and row.unit_id


def test_a_new_account_lands_in_the_managers_own_unit():
    world = World("us2-add")
    for person, unit in ((world.lead, world.inside.pk), (world.boss, None)):
        response = authenticated_client(person).post(
            reverse("admin-membership-list-create", args=[world.space.pk]),
            {"username": "newcomer", "role_id": _role(world).pk}, format="json")
        assert response.status_code == 201, response.data
        assert _unit_of(MakerspaceMembership.objects.get(user_id=response.data["user"]["id"])) == unit


def test_an_invitation_carries_the_managers_own_unit():
    world = World("us2-invite")
    mine = invite_membership(world.lead, world.space, "one@example.test", _role(world))
    wide = invite_membership(world.boss, world.space, "two@example.test", _role(world))
    assert MembershipRequestUnit.objects.get(request=mine).unit == world.inside
    assert not MembershipRequestUnit.objects.filter(request=wide).exists()


@pytest.mark.parametrize("status", ["active", "revoked"])
def test_a_person_outside_the_unit_is_neither_revealed_nor_brought_back(status):
    world = World(f"us2-far-{status}")
    far = _verified(world.far.user)
    MakerspaceMembership.objects.filter(pk=world.far.pk).update(status=status)
    post = lambda email: authenticated_client(world.lead).post(  # noqa: E731
        reverse("admin-membership-list-create", args=[world.space.pk]),
        {"username": "x", "email": email, "role_id": _role(world).pk}, format="json")
    known, unknown = post(far.email), post("nobody@example.test")
    assert (known.status_code, set(known.json())) == (unknown.status_code, set(unknown.json())) == (202, set(known.json()))
    told = {key: value for key, value in known.json().items() if key != "invite_email"}  # the typed address
    assert known.json()["invite_email"] == far.email and far.username not in str(told)
    with pytest.raises(AdmissionError) as refused:
        claim_invitation(far, known.json()["id"])
    assert refused.value.detail["code"] == "membership_invitation_unclaimable"
    world.far.refresh_from_db()
    assert world.far.status == status and _unit_of(world.far) == world.outside.pk


def test_a_far_member_who_asks_for_this_unit_is_decided_by_whole_space_staff():
    world = World("us2-return")
    MakerspaceMembership.objects.filter(pk=world.far.pk).update(status="revoked")
    row = MembershipRequest.objects.create(makerspace=world.space, user=world.far.user, kind="request",
                                           state="requested", requested_by=world.far.user)
    MembershipRequestUnit.objects.create(makerspace=world.space, request=row, unit=world.inside)
    with pytest.raises(PermissionDenied) as refused:
        approve_request(world.lead, row, _role(world))
    assert refused.value.detail["code"] == "unit_scope_forbids"
    world.far.refresh_from_db()
    assert world.far.status == "revoked"


def test_a_limited_manager_reads_the_exact_reason_about_an_applicant_of_the_unit():
    """An applicant has no membership yet; the unit on the application says whose applicant they are."""
    from apps.hardware_requests.lending_privacy import LendingRulesNotMet
    from apps.makerspaces import minors
    from apps.makerspaces.community_policy import CommunityError
    from apps.makerspaces.membership_admission import advance
    from apps.makerspaces.membership_admission_settings import settings_for
    from tests.return_helpers import make_user
    world, today = World("us2-reason"), timezone.localdate()
    minors.publish_terms(world.boss, world.space, "I consent.", "v1")

    def application(name, unit):
        user = _verified(make_user(name))
        minors.record_minor(world.boss, world.space, user,
                            date_of_birth=today.replace(year=today.year - 15, day=1).isoformat())
        row = MembershipRequest.objects.create(
            makerspace=world.space, user=user, kind="request", state="requested", requested_by=user, admission_managed=True)
        if unit:
            MembershipRequestUnit.objects.create(makerspace=world.space, request=row, unit=unit)
        return row

    mine = application("us2-mine", world.inside)
    with pytest.raises(CommunityError) as exact:
        approve_request(world.lead, mine, _role(world))
    assert "guardian" in exact.value.error_code
    for row in (application("us2-theirs", world.outside), application("us2-nobodys", None)):
        row.approved_at, row.assigned_role = timezone.now(), _role(world)
        # `advance` locks the applicant, so it runs inside its caller's transaction.
        with pytest.raises(LendingRulesNotMet), transaction.atomic():
            advance(world.lead, row, settings_for(world.space))
        with pytest.raises(CommunityError), transaction.atomic():
            advance(world.boss, row, settings_for(world.space))


def test_an_active_member_of_the_unit_is_still_named_as_one():
    world = World("us2-near")
    near, far = _verified(world.near.user), _verified(world.far.user)
    with pytest.raises(Exception, match="already an active member"):
        invite_membership(world.lead, world.space, near.email, _role(world))
    with pytest.raises(Exception, match="already an active member"):
        invite_membership(world.boss, world.space, far.email, _role(world))


def test_a_walk_in_lands_in_the_unit_and_a_guest_pass_needs_the_whole_space(monkeypatch):
    world = World("us2-walkin")
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda space: False)
    assert _unit_of(create_walk_in_member(world.lead, world.space, display_name="Ann")) == world.inside.pk
    assert _unit_of(create_walk_in_member(world.boss, world.space, display_name="Bob")) is None
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda space: True)
    people = User.objects.count()
    with pytest.raises(PermissionDenied) as refused:
        create_walk_in_member(world.lead, world.space, display_name="Cid")
    assert refused.value.detail["code"] == "unit_scope_forbids" and User.objects.count() == people


def test_the_import_does_not_tell_who_is_a_member_elsewhere():
    from apps.admin_api.bulk_import_members import existing_state
    world = World("us2-import")
    near, far = _verified(world.near.user), _verified(world.far.user)
    assert existing_state(world.space, world.lead)["member_emails"] >= {near.email}
    assert far.email not in existing_state(world.space, world.lead)["member_emails"]
    assert {near.email, far.email} <= existing_state(world.space, world.boss)["member_emails"]
