"""Round 2 F5: "This wasn't me" names only managers who can actually reset two-step sign-in."""

import pytest

from apps.accounts.security_not_me import mfa_reset_contacts
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership

pytestmark = pytest.mark.django_db


def test_only_an_active_staff_row_names_the_spaces_manager():
    space = Makerspace.objects.create(name="Contacts Lab", slug="contacts-lab")
    other = Makerspace.objects.create(name="Member Lab", slug="member-lab")
    member = User.objects.create_user(username="r2-member", password="x-Pass-9-long")
    MakerspaceMembership.objects.create(user=member, makerspace=space, role="member", status="active")

    assert mfa_reset_contacts(member)["space_managers_of"] == []

    staff = User.objects.create_user(username="r2-staff", password="x-Pass-9-long")
    MakerspaceMembership.objects.create(user=staff, makerspace=space,
                                        role=MakerspaceMembership.Role.INVENTORY_MANAGER, status="active")
    MakerspaceMembership.objects.create(user=staff, makerspace=other, role="member", status="active")

    assert mfa_reset_contacts(staff)["space_managers_of"] == [{"name": "Contacts Lab", "slug": "contacts-lab"}]
