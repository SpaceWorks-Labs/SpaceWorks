"""Round 2 F5: "This wasn't me" names only managers who can actually reset two-step sign-in."""

import pytest

from apps.accounts.security_not_me import mfa_reset_contacts
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_membership, make_staff

pytestmark = pytest.mark.django_db


def test_only_an_active_staff_row_names_the_spaces_manager():
    space = Makerspace.objects.create(name="Contacts Lab", slug="contacts-lab")
    other = Makerspace.objects.create(name="Member Lab", slug="member-lab")
    member = User.objects.create_user(username="r2-member", password="x-Pass-9-long")
    make_membership(member, space)
    assert mfa_reset_contacts(member)["space_managers_of"] == []

    # A staff-TRACK row: a plain ``objects.create`` makes a community row whatever its role says.
    staff = make_staff(space, username="r2-staff", role_slug="inventory_manager", password="x-Pass-9-long")
    make_membership(staff, other)
    assert mfa_reset_contacts(staff)["space_managers_of"] == [{"name": "Contacts Lab", "slug": "contacts-lab"}]
