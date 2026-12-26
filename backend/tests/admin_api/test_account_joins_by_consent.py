"""An existing account joins only when its owner accepts, and nobody holds another person's password
(unit-scope-2 F9, decision 2255)."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PasswordResetEnvelope, User
from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from tests.accounts import deletion_factories as records
from tests.accounts.account_factories import grant_staff_role, make_membership, make_staff
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    space, other = make_space("consent-a"), make_space("consent-b")
    manager = make_staff(space, username="consent-manager", access_status="active")
    return space, other, manager, authenticated_client(manager)


def _role(space):
    return space.roles.get(slug="member")


def _add(api, space, **body):
    return api.post(reverse("admin-membership-list-create", args=[space.pk]),
                    {"role_id": _role(space).pk, **body}, format="json")


def _reset(api, user, body=None):
    return api.post(reverse("admin-user-reset-password", args=[user.pk]), body or {}, format="json")


def _created(api, space, username="counter"):
    response = _add(api, space, username=username)
    assert response.status_code == 201, response.data
    return User.objects.get(pk=response.data["user"]["id"])


def _outsider(name="consent-victim"):
    user = make_user(name, access_status="active", first_name="Hiddenperson")
    user.set_password("The owner knows this 19!")
    user.save(update_fields=["password"])
    return user


def test_adding_by_username_never_reaches_an_existing_account(world):
    space, _other, _manager, api = world
    victim = _outsider()
    taken, free = _add(api, space, username=victim.username), _add(api, space, username="consent-nobody")
    assert taken.status_code == free.status_code == 201
    for response in (taken, free):
        assert set(response.data) == set(taken.data)
        assert response.data["user"]["id"] != victim.pk and response.data["user"]["email"] == ""
    assert taken.data["user"]["username"] != victim.username
    assert not MakerspaceMembership.objects.filter(user=victim).exists()


def test_adding_never_reactivates_a_former_member(world):
    space, _other, _manager, api = world
    former = _outsider("consent-former")
    row = make_membership(former, space, status="revoked")
    assert _add(api, space, username=former.username).status_code == 201
    invited = _add(api, space, username=former.username, email=former.email)
    assert invited.status_code == 202, invited.data
    row.refresh_from_db()
    assert row.status == "revoked"


def test_adding_by_email_invites_with_the_same_answer(world):
    space, _other, manager, api = world
    victim = _outsider()
    known = _add(api, space, username="x", email=victim.email)
    unknown = _add(api, space, username="x", email="nobody@example.test")
    assert known.status_code == unknown.status_code == 202, known.data
    varying = {"id", "invite_email", "created_at"}
    assert {k: v for k, v in known.data.items() if k not in varying} == {
        k: v for k, v in unknown.data.items() if k not in varying}
    assert known.data["user"] is None
    assert not MakerspaceMembership.objects.filter(user=victim).exists()
    assert not User.objects.filter(email="nobody@example.test").exists()
    # The register finds the invitation by the typed address, never through the account behind it.
    listing = reverse("admin-membership-requests")
    found = api.get(listing, {"makerspace_id": space.pk, "q": "Hiddenperson"})
    assert found.status_code == 200, found.data
    assert found.data["results"] == []
    # Withdrawing the invitation tells nothing either.
    row = MembershipRequest.objects.get(pk=known.data["id"])
    withdrawn = api.post(reverse("admin-membership-request-revoke", args=[row.pk]), {"reason": "No"}, format="json")
    assert withdrawn.status_code == 200 and withdrawn.data["user"] is None
    assert row.invited_by_id == manager.pk


@pytest.mark.parametrize("verified", [False, True])
def test_a_manager_cannot_approve_an_invitation_nobody_accepted(world, verified):
    space, _other, _manager, api = world
    victim = _outsider()
    if verified:
        victim.email_verified_at = timezone.now()
        victim.save(update_fields=["email_verified_at"])
    answers = []
    for email in (victim.email, "nobody@example.test"):
        invitation = _add(api, space, username="x", email=email)
        answers.append(api.post(reverse("admin-membership-request-approve", args=[invitation.data["id"]]),
                                {"role_id": _role(space).pk}, format="json"))
    assert [(a.status_code, a.data["code"], str(a.data["detail"])) for a in answers] == [
        (400, "invitation_not_accepted", str(answers[0].data["detail"]))] * 2
    assert not MakerspaceMembership.objects.filter(user=victim).exists()


def test_nobody_chooses_a_password_for_someone_else(world):
    space, _other, _manager, api = world
    refused = _add(api, space, username="chosen", password="Chosen by staff 19!")
    assert refused.status_code == 400 and "password" in refused.data
    person = _created(api, space)
    assert not person.has_usable_password()
    refused = _reset(api, person, {"password": "Chosen by staff 19!"})
    assert refused.status_code == 400 and "password" in refused.data
    person.refresh_from_db()
    assert not person.has_usable_password()


def test_a_new_unused_account_of_this_space_gets_a_temporary_password_more_than_once(world):
    space, _other, _manager, api = world
    person = _created(api, space)
    for _ in range(2):
        response = _reset(api, person)
        assert response.status_code == 200, response.data
        assert response.data["outcome"] == "temporary_password"
        person.refresh_from_db()
        assert person.check_password(response.data["temporary_password"]) and person.must_change_password
    assert person.security_alerts.filter(kind="password_changed").count() == 2  # told every time


def test_the_notice_of_the_first_temporary_password_does_not_refuse_the_second(
        world, monkeypatch, django_capture_on_commit_callbacks):
    """The notice task runs between the two and notes its outcome under the person's own name."""
    monkeypatch.setattr("apps.integrations.notification_cutover.sending_allowed", lambda: True)
    space, _other, _manager, api = world
    person = _created(api, space)
    notes = AuditLog.objects.filter(actor=person, action__startswith="auth.security_alert_")
    for told in (1, 2):
        with django_capture_on_commit_callbacks(execute=True):
            response = _reset(api, person)
        assert (response.status_code, response.data["outcome"]) == (200, "temporary_password"), response.data
        # Each reset has its own notice, handled once; without a confirmed address no mail can go out.
        assert list(person.security_alerts.values_list("kind", "delivery_state")) == [("password_changed", "skipped")] * told
        assert sorted(notes.values_list("action", flat=True)) == (
            ["auth.security_alert_queued"] * told + ["auth.security_alert_skipped"] * told)


def _former_staff(user, other):
    grant_staff_role(user, other, role_slug="inventory_manager", status="revoked")


@pytest.mark.parametrize("record", [
    lambda user, other: records.loan(user, other),
    lambda user, other: records.registration(user, other),
    lambda user, other: records.booking(user, other),
    lambda user, other: records.payment(user, other),
    lambda user, other: make_membership(user, other),
    _former_staff,
], ids=["loan", "event", "booking", "payment", "member", "former-staff"])
def test_a_record_in_another_space_means_an_email_and_no_password(world, record):
    """The second step on its own: even for an account this space created."""
    space, other, manager, api = world
    person = _created(api, space)
    person.email = "own-address@example.test"
    person.save(update_fields=["email"])
    record(person, other)
    before = User.objects.get(pk=person.pk).password
    response = _reset(api, person)
    assert response.status_code == 200, response.data
    assert (response.data["outcome"], response.data["temporary_password"]) == ("email_sent", None)
    assert User.objects.get(pk=person.pk).password == before
    assert PasswordResetEnvelope.objects.filter(user=person).exists()
    assert AuditLog.objects.filter(action="user.password_reset_link_sent", makerspace=space, actor=manager,
                                   target_id=str(person.pk)).exists()


def _signed_in(user):
    from apps.accounts.tokens import SpaceWorksRefreshToken
    SpaceWorksRefreshToken.for_user(user)


def _confirmed(user):
    User.objects.filter(pk=user.pk).update(email_verified_at=timezone.now())


@pytest.mark.parametrize("used", [_signed_in, _confirmed], ids=["signed-in", "confirmed-address"])
def test_a_used_account_gets_an_email(world, used):
    space, _other, _manager, api = world
    person = _created(api, space)
    person.email = "own-address@example.test"
    person.save(update_fields=["email"])
    used(person)
    assert _reset(api, person).data["outcome"] == "email_sent"


def test_an_account_used_long_ago_still_gets_an_email(world, client):
    """Only the audit row with the person as actor is left of the sign-in (F9-r2 F6)."""
    from apps.accounts import models as accounts
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
    space, _other, _manager, api = world
    person = _created(api, space)
    password = _reset(api, person).data["temporary_password"]
    signed_in = client.post(reverse("auth-login"), {"username": person.username, "password": password},
                            content_type="application/json")
    assert signed_in.status_code == 200, signed_in.content
    OutstandingToken.objects.filter(user=person).delete()
    for model in (accounts.KnownDevice, accounts.KnownNetwork, accounts.SecurityAlert):
        model.objects.filter(user=person).delete()
    assert AuditLog.objects.filter(actor=person).exists()
    answer = _reset(api, person)
    assert answer.status_code != 200 or not answer.data["temporary_password"]


def test_the_refusal_says_nothing_about_a_role_elsewhere(world):
    space, other, _manager, api = world
    person = _outsider("consent-staff")
    make_membership(person, space)
    grant_staff_role(person, other)
    refused = _reset(api, person)
    assert refused.status_code == 403
    text = str(refused.data).lower()
    assert "staff" not in text
    here = make_staff(space, username="consent-here", role_slug="inventory_manager")
    make_membership(here, space)
    assert "staff authority" in str(_reset(api, here).data)


def test_a_person_who_changed_address_can_be_invited_again(world):
    space, _other, _manager, api = world
    person = _outsider("consent-moved")
    _confirmed(person)
    own = MembershipRequest.objects
    first = _add(api, space, username="x", email=person.email)
    User.objects.filter(pk=person.pk).update(email="moved@example.test")
    second = _add(api, space, username="x", email="moved@example.test")
    assert (first.status_code, second.status_code) == (202, 202), second.data
    assert own.get(pk=first.data["id"]).state == "canceled" and own.get(pk=second.data["id"]).state == "invited"
    person.refresh_from_db()
    membership_services.claim_invitation(person, second.data["id"])


def test_a_person_who_changed_address_can_be_referred_again(world):
    space, _other, _manager, api = world
    referrer, person = _outsider("consent-referrer"), _outsider("consent-referred")
    make_membership(referrer, space, can_refer=True)
    type(space).objects.filter(pk=space.pk).update(referrals_enabled=True)
    first = membership_services.refer_membership(referrer, space, person.email)
    User.objects.filter(pk=person.pk).update(email="moved-again@example.test")
    second = membership_services.refer_membership(referrer, space, "moved-again@example.test")
    first.refresh_from_db()
    assert (first.state, second.state, second.user_id) == ("canceled", "invited", person.pk)


def test_a_member_this_space_did_not_create_gets_an_email_and_keeps_the_password(world):
    space, _other, _manager, api = world
    member = _outsider("consent-member")
    make_membership(member, space)
    response = _reset(api, member)
    assert response.data["outcome"] == "email_sent" and response.data["temporary_password"] is None
    member.refresh_from_db()
    assert member.check_password("The owner knows this 19!")


def test_without_a_working_address_the_platform_admin_helps(world, monkeypatch):
    space, _other, manager, api = world
    member = _outsider("consent-no-mail")
    make_membership(member, space)
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: False)
    refused = _reset(api, member)
    assert (refused.status_code, refused.data["code"]) == (409, "password_reset_unavailable")
    root = User.objects.create_superuser(username="consent-root")
    from apps.admin_api.services_user_access import reset_user_password
    result = reset_user_password(root, member.pk)
    member.refresh_from_db()
    assert member.check_password(result.temporary_password)
    chosen = reset_user_password(root, member.pk, password="Chosen by the operator 19!")
    assert chosen.temporary_password == "Chosen by the operator 19!"
    assert manager.pk != root.pk


def test_an_account_the_platform_admin_created_gets_no_temporary_password(world):
    space, _other, _manager, api = world
    root = User.objects.create_superuser(username="consent-root-2")
    person = _created(authenticated_client(root), space)
    refused = _reset(api, person)
    assert (refused.status_code, refused.data["code"]) == (409, "password_reset_unavailable")


def test_the_account_joins_when_its_owner_accepts(world):
    space, _other, _manager, api = world
    victim = _outsider()
    _confirmed(victim)
    victim.refresh_from_db()
    invitation = _add(api, space, username="x", email=victim.email)
    membership_services.claim_invitation(victim, invitation.data["id"])
    approved = api.post(reverse("admin-membership-request-approve", args=[invitation.data["id"]]),
                        {"role_id": _role(space).pk}, format="json")
    assert approved.status_code == 200, approved.data
    assert MakerspaceMembership.objects.get(user=victim, makerspace=space).status == "active"
