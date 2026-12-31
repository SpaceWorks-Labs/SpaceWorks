"""unit-scope-2-F9-r2 F1 (decision 2292b): a pass by e-mail address never tells staff who has an account elsewhere."""
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import DayPassProduct, GuestPass, GuestPassInvite, MakerspaceMembership
from apps.payments.models import Payment
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.l4_helpers import features_on, space_with_manager
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


class World:
    def __init__(self):
        self.space, manager = space_with_manager("staff-invites")
        _on(self.space)
        self.manager_user = manager
        self.manager = authenticated_client(manager)
        self.elsewhere = _member(_on(make_space("staff-invites-b")), "si-elsewhere")
        self.product = DayPassProduct.objects.create(makerspace=self.space, name="Day", amount=Decimal("5"), currency="EUR")

    def url(self, name, *args):
        return reverse(name, args=[self.space.pk, *args])

    def issue(self, email, client=None, **extra):
        return (client or self.manager).post(self.url("admin-guest-passes"), {"holder_email": email, **extra}, format="json")

    def sell(self, email):
        return self.manager.post(self.url("admin-guest-pass-sale"),
                                 {"holder_email": email, "product_id": self.product.pk}, format="json")

    def offers(self, person):
        return authenticated_client(person).get(self.url("member-guest-invitations"))

    def accept(self, person, invite_id, offer=None):
        """`offer`: what the person read; without it they read a free pass."""
        read = {key: offer[key] for key in ("amount", "currency", "product_name")} if offer else {}
        return authenticated_client(person).post(self.url("member-guest-invitation-accept", invite_id), read, format="json")


@pytest.fixture
def world():
    return World()


def _shape(answer):
    """The answer without what staff themselves typed."""
    body = answer.json()
    row = {key: value for key, value in body["invitation"].items() if key not in {"id", "email", "created_at"}}
    return answer.status_code, body["detail"], row


@pytest.mark.parametrize("call", ["issue", "sell"])
def test_an_account_of_another_space_and_no_account_answer_the_same(world, call):
    known, unknown = (getattr(world, call)(email) for email in (world.elsewhere.email, "nobody@example.test"))
    assert _shape(known) == _shape(unknown) and known.status_code == 202
    assert world.elsewhere.username not in known.json()["invitation"]["sponsor_name"] + known.json()["detail"]
    assert world.manager.get(world.url("admin-guest-passes")).json()["count"] == 0
    listed = world.manager.get(world.url("admin-guest-invitations")).json()
    assert [row["email"] for row in listed] == ["nobody@example.test", world.elsewhere.email]
    assert all("holder" not in key for key in listed[0])
    assert not GuestPass.objects.filter(makerspace=world.space).exists() and not Payment.objects.exists()


def test_someone_tied_to_this_space_still_gets_the_pass_at_once(world):
    here = known_here(world.space, user("si-here"))
    answer = world.issue(here.email)
    assert answer.status_code == 201 and answer.json()["holder_id"] == here.pk


def test_the_pass_exists_only_after_the_person_accepts(world):
    world.issue(world.elsewhere.email)
    offer = world.offers(world.elsewhere).json()[0]
    accepted = world.accept(world.elsewhere, offer["id"])
    assert accepted.status_code == 200, accepted.data
    row = GuestPass.objects.get(makerspace=world.space)
    assert (row.holder_id, row.issued_by_id) == (world.elsewhere.pk, world.manager_user.pk)
    assert world.manager.get(world.url("admin-guest-passes")).json()["results"][0]["holder_id"] == world.elsewhere.pk
    assert world.offers(world.elsewhere).json() == world.manager.get(world.url("admin-guest-invitations")).json() == []
    assert world.accept(world.elsewhere, offer["id"]).json()["code"] == "invitation_closed"
    assert AuditLog.objects.filter(makerspace=world.space, action="membership.guest_invite_accepted").count() == 1


def test_a_priced_offer_shows_its_price_and_is_owed_only_after_accepting(world):
    world.sell(world.elsewhere.email)
    offer = world.offers(world.elsewhere).json()[0]
    assert (offer["product_name"], offer["amount"], offer["currency"]) == ("Day", "5.00", "EUR")
    assert world.accept(world.elsewhere, offer["id"], offer).status_code == 200
    charge = Payment.objects.get(makerspace=world.space)
    assert (charge.member_id, charge.amount) == (world.elsewhere.pk, Decimal("5"))


def _other_product(world):
    GuestPassInvite.objects.update(product=DayPassProduct.objects.create(
        makerspace=world.space, name="Other", amount=Decimal("5"), currency="EUR"))


@pytest.mark.parametrize("change", [
    lambda world: DayPassProduct.objects.update(amount=Decimal("9")),
    lambda world: DayPassProduct.objects.update(currency="USD"),
    _other_product,
])
def test_an_offer_that_changed_is_shown_again_before_it_can_be_accepted(world, change):
    """aud-security-3-r4 F2."""
    world.sell(world.elsewhere.email)
    read = world.offers(world.elsewhere).json()[0]
    change(world)
    refused = world.accept(world.elsewhere, read["id"], read)
    assert (refused.status_code, refused.json()["code"]) == (409, "offer_changed")
    now = world.offers(world.elsewhere).json()[0]
    assert refused.json()["offer"] == now != read
    assert not GuestPass.objects.filter(makerspace=world.space).exists() and not Payment.objects.exists()
    assert world.accept(world.elsewhere, now["id"], now).status_code == 200
    assert Payment.objects.get(makerspace=world.space).amount == Decimal(now["amount"])


def test_a_free_offer_that_got_a_price_is_not_accepted_as_free(world):
    world.issue(world.elsewhere.email)
    free = world.offers(world.elsewhere).json()[0]
    world.sell(world.elsewhere.email)  # the same address and day: the same invitation, now with a price
    for read in (free, None):
        assert world.accept(world.elsewhere, free["id"], read).json()["code"] == "offer_changed"
    assert not Payment.objects.exists()


def test_an_address_nobody_confirmed_and_another_person_see_and_accept_nothing(world):
    world.issue(world.elsewhere.email)
    invite = GuestPassInvite.objects.get()
    type(world.elsewhere).objects.filter(pk=world.elsewhere.pk).update(email_verified_at=None)
    world.elsewhere.refresh_from_db()
    url = world.url("member-guest-invitation-accept", invite.pk)
    for person in (world.elsewhere, user("si-stranger")):
        hidden = world.offers(person)
        missing = authenticated_client(person).get(reverse("member-guest-invitations", args=[2147483647]))
        assert (hidden.status_code, hidden.json()) == (missing.status_code, missing.json()) == (404, missing.json())
        assert authenticated_client(person).post(url, format="json").status_code == 404
    assert not GuestPass.objects.filter(makerspace=world.space).exists()


def test_a_withdrawn_offer_and_one_whose_sender_lost_the_role_cannot_be_accepted(world):
    world.issue(world.elsewhere.email)
    invite = GuestPassInvite.objects.get()
    staff = MakerspaceMembership.staff_tracks.filter(makerspace=world.space, user=world.manager_user)
    assert staff.update(status="revoked") == 1
    assert world.accept(world.elsewhere, invite.pk).status_code == 404
    staff.update(status="active")
    back = world.url("admin-guest-invitation-withdraw", invite.pk)
    assert [world.manager.post(back).status_code for _ in range(2)] == [204, 404]
    assert world.accept(world.elsewhere, invite.pk).status_code == 404


def test_the_same_offer_twice_keeps_one_invitation(world):
    first, second = world.issue("nobody@example.test"), world.issue("Nobody@example.test")
    assert first.json()["invitation"]["id"] == second.json()["invitation"]["id"]
    assert AuditLog.objects.filter(makerspace=world.space, action="membership.guest_invited_by_staff").count() == 1


def test_another_spaces_manager_and_a_plain_member_reach_no_invitation(world):
    world.issue(world.elsewhere.email)
    invite = GuestPassInvite.objects.get()
    _other, foreign = space_with_manager("staff-invites-c")
    for person in (foreign, _member(world.space, "si-plain")):
        client = authenticated_client(person)
        assert client.get(world.url("admin-guest-invitations")).status_code in (403, 404)
        assert client.post(world.url("admin-guest-invitation-withdraw", invite.pk)).status_code in (403, 404)
    invite.refresh_from_db()
    assert invite.withdrawn_at is None


def test_anonymous_callers_are_refused_on_every_invitation_route(world):
    world.issue(world.elsewhere.email)
    pk = GuestPassInvite.objects.get().pk
    urls = [world.url("member-guest-invitation-accept", pk), world.url("member-sponsored-invite-withdraw"),
            world.url("admin-guest-invitation-withdraw", pk)]
    assert {APIClient().post(url, {}, format="json").status_code for url in urls} == {401}


def test_a_walk_in_record_does_not_answer_for_an_account_with_the_same_address(world):
    walk_in = known_here(world.space, user("si-walk-in"))
    type(walk_in).objects.filter(pk=walk_in.pk).update(is_walk_in=True, email_verified_at=None)
    account = known_here(world.space, user("si-account"))
    type(account).objects.filter(pk=account.pk).update(email=walk_in.email)
    refused = world.issue(walk_in.email)  # unit-scope-2 r3 F5: which one is asked, never guessed
    assert refused.status_code == 400 and not GuestPass.objects.filter(holder__in=[walk_in, account], kind="day").exists()
    assert str(account.pk) in str(refused.json()["holder_email"]) and str(walk_in.pk) in str(refused.json()["holder_email"])


def test_the_roster_says_when_the_holder_is_a_walk_in(world):
    walk_in = known_here(world.space, user("si-desk"))
    type(walk_in).objects.filter(pk=walk_in.pk).update(is_walk_in=True)
    assert world.issue(walk_in.email).json()["holder_is_walk_in"] is True


def test_staff_limited_to_one_unit_find_and_invite_no_guest(world, monkeypatch):
    features_on(world.space, "units", "unit_scoped_staff")
    monkeypatch.setattr("apps.admin_api.views_guest_passes.is_narrowed", lambda *args: True)
    answers = [world.issue(email) for email in (world.elsewhere.email, "nobody@example.test")]
    assert [answer.status_code for answer in answers] == [404, 404] and answers[0].json() == answers[1].json()
    assert not GuestPassInvite.objects.exists()


def test_the_offer_ends_with_its_day(world):
    world.issue(world.elsewhere.email)
    GuestPassInvite.objects.update(valid_until=timezone.now())
    assert world.offers(world.elsewhere).json() == []


def test_an_offer_whose_sponsor_left_is_gone_for_the_guest_and_marked_for_the_desk(world):
    sponsor = _member(world.space, "si-sponsor")
    guest = world.elsewhere
    assert world.issue(guest.email, sponsor_id=sponsor.pk).status_code == 202
    [offer] = world.offers(guest).json()
    listed = lambda: world.manager.get(world.url("admin-guest-invitations")).json()
    assert [row["blocked_by"] for row in listed()] == [""]
    MakerspaceMembership.objects.filter(makerspace=world.space, user=sponsor).update(status="revoked")
    assert world.offers(guest).json() == []
    refused = world.accept(guest, offer["id"])
    assert (refused.status_code, refused.json()["code"]) == (404, "invitation_closed")
    assert [(row["email"], row["blocked_by"]) for row in listed()] == [(guest.email, "sponsor")]
