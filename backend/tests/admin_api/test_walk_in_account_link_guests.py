"""persona-fx-borrowers F7 round 2: guest-pass walk-ins, password sign-in off, and the check under the row lock."""

import pytest
from django.urls import reverse

from apps.accounts import walk_in_account_link as link
from apps.accounts.models import PlatformLoginMethods
from apps.makerspaces.models import GuestPass, MakerspaceMembership
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.admin_api.test_member_scope_b15 import World
from tests.admin_api.test_walk_in_account_link_f7 import _redeem, _token, mails  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def guest(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda space: True)
    world = World("walkin-guest")
    row = create_walk_in_member(world.boss, world.space, display_name="Gil", email="gil@example.test")
    assert isinstance(row, GuestPass)
    assert not MakerspaceMembership.objects.filter(user=row.holder).exists()
    return world, row.holder


def _send(actor, space, user):
    url = reverse("admin-walk-in-account-link", kwargs={"makerspace_id": space.pk, "user_id": user.pk})
    return authenticated_client(actor).post(url, format="json")


def test_a_guest_pass_walk_in_gets_the_link_from_whole_space_staff_only(guest, mails):  # noqa: F811
    world, person = guest
    assert _send(world.lead, world.space, person).status_code == 404  # a guest is in no unit
    other = World("walkin-guest-other")
    assert _send(other.boss, world.space, person).status_code == 404
    assert _send(other.boss, other.space, person).status_code == 404
    assert mails == []
    answer = _send(world.boss, world.space, person)
    assert answer.status_code == 200, answer.data
    assert [mail["to_email"] for mail in mails] == ["gil@example.test"]
    assert _redeem(_token(mails[0])).status_code == 200
    person.refresh_from_db()
    assert not person.is_walk_in and GuestPass.objects.filter(holder=person).exists()


def test_password_sign_in_off_sends_nothing_and_an_older_link_changes_nothing(guest, mails):  # noqa: F811
    world, person = guest
    assert _send(world.boss, world.space, person).status_code == 200
    PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"password_enabled": False})
    refused = _send(world.boss, world.space, person)
    assert (refused.status_code, refused.data["code"]) == (409, "account_link_password_off")
    assert len(mails) == 1
    late = _redeem(_token(mails[0]))
    assert (late.status_code, late.data["code"]) == (400, "account_link_password_off")
    person.refresh_from_db()
    assert person.is_walk_in


def test_a_switched_off_record_gets_no_mail(guest, mails):  # noqa: F811
    world, person = guest
    type(person).objects.filter(pk=person.pk).update(is_active=False)
    refused = _send(world.boss, world.space, person)
    assert (refused.status_code, refused.data["code"]) == (409, "account_link_not_possible")
    assert mails == []


@pytest.mark.parametrize("change", [{"email": "corrected@example.test"}, {"is_active": False}])
def test_a_change_before_the_lock_undoes_the_whole_step(guest, mails, monkeypatch, change):  # noqa: F811
    world, person = guest
    assert _send(world.boss, world.space, person).status_code == 200
    real = link.transition_walk_in_to_account

    def after_a_change(user, **kwargs):
        type(person).objects.filter(pk=user.pk).update(**change)
        return real(user, **kwargs)

    monkeypatch.setattr(link, "transition_walk_in_to_account", after_a_change)
    refused = _redeem(_token(mails[0]))
    assert (refused.status_code, refused.data["code"]) == (400, "account_link_invalid")
    person.refresh_from_db()
    assert person.is_walk_in and not person.has_usable_password() and person.email_verified_at is None
