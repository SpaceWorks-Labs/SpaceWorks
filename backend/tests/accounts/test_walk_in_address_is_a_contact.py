"""An address typed at the desk blocks nobody and hints at no account (unit-scope-2 F9-r2 F4)."""

import pytest
from django.urls import reverse

from apps.accounts.email_change import _holder
from apps.accounts.login_context import resolve_identifier
from apps.accounts.models import User
from apps.accounts.password_reset_context import resolve_account
from apps.accounts.services_registration import register_member
from apps.accounts.transition_services import transition_walk_in_to_account
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.return_helpers import authenticated_client, make_space

from .account_factories import make_staff
from .ua1_helpers import person

pytestmark = pytest.mark.django_db
ADDRESS = "owner@example.test"


@pytest.fixture
def desk():
    space = make_space("contact-desk")
    return space, make_staff(space, username="contact-manager", access_status="active")


def _walk_in(desk, name="Desk Person", email=ADDRESS):
    space, manager = desk
    return create_walk_in_member(manager, space, display_name=name, email=email)


def test_the_owner_signs_up_and_the_record_stays_whole(desk):
    record = _walk_in(desk)
    owner = register_member("Real Owner", ADDRESS, "", "A long enough phrase 19!")
    assert owner is not None and owner.pk != record.user_id and owner.email == ADDRESS and not owner.is_walk_in
    record.refresh_from_db()
    walk_in = User.objects.get(pk=record.user_id)
    assert record.status == "active" and walk_in.is_walk_in and walk_in.email == ADDRESS
    assert walk_in.email_verified_at is None


def test_an_owner_can_move_an_account_to_the_address(desk):
    _walk_in(desk)
    assert _holder(person("mover"), ADDRESS) is None


def test_every_lookup_by_address_finds_the_account_and_never_the_record(desk):
    _walk_in(desk)
    assert resolve_identifier(ADDRESS, None) is None and resolve_account(ADDRESS) is None
    owner = person("owner", email=ADDRESS)
    assert resolve_identifier(ADDRESS, None) == owner and resolve_account(ADDRESS) == owner


def test_staff_see_the_same_for_a_known_and_an_unknown_address(desk):
    space, manager = desk
    person("owner", email=ADDRESS)
    known, unknown, again = _walk_in(desk), _walk_in(desk, email="nobody@example.test"), _walk_in(desk, name="Twin")
    rows = authenticated_client(manager).get(
        reverse("admin-memberships-roster"), {"makerspace_id": space.pk}).data["results"]
    shown = {row["user"]["id"]: row["user"] for row in rows}
    assert [(shown[row.user_id]["email"], shown[row.user_id]["is_walk_in"]) for row in (known, unknown, again)] == [
        (ADDRESS, True), ("nobody@example.test", True), (ADDRESS, True)]
    assert shown[manager.pk]["is_walk_in"] is False if manager.pk in shown else True


def test_a_record_that_becomes_an_account_leaves_a_taken_address_to_its_owner(desk):
    owner = person("owner", email=ADDRESS)
    record = _walk_in(desk)
    account = transition_walk_in_to_account(record.user, actor=None, address_proven=True)
    owner.refresh_from_db()
    assert (account.is_walk_in, account.email, owner.email) == (False, "", ADDRESS)


@pytest.mark.parametrize("proven,kept", [(False, ""), (True, ADDRESS)])
def test_an_address_nobody_confirmed_does_not_stay_on_the_new_account(desk, proven, kept):
    """r3 F10: its owner could otherwise take the account over with "Forgot password"."""
    from apps.accounts.services_password_reset import request_password_reset

    def write_password(user):
        user.set_password("Chosen in the control panel 19!")
        user.save(update_fields=["password"])
    account = transition_walk_in_to_account(
        _walk_in(desk).user, actor=None, credential_writer=write_password, address_proven=proven)
    assert User.objects.get(pk=account.pk).email == kept
    if not proven:
        assert resolve_account(ADDRESS) is None and request_password_reset(ADDRESS) is None
