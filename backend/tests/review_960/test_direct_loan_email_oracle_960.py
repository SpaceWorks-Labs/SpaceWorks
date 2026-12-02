"""REVIEW-960 F2: `direct-loan-members?q=` matches member e-mail for a desk that lacks MANAGE_MEMBERS
(FIX-955 finding 4 restricted exactly this on four other lists)."""
import pytest

from apps.accounts import rbac
from apps.accounts.models import User
from tests.accounts.account_factories import make_membership
from tests.audit_explorer_helpers import custom_role_member
from tests.hardware_requests.test_direct_loan_member_search_uxfix2 import _members, _world
from tests.makerspaces.test_membership_j1 import user
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_desk_without_manage_members_cannot_probe_member_email():
    space, manager = _world("rev960-dl")
    person = user("rev960-borrower")
    User.objects.filter(pk=person.pk).update(email="rev960-secret@example.test")
    make_membership(person, space)
    desk = custom_role_member(space, "rev960-desk", [rbac.Action.ISSUE_DIRECT_LOAN])
    assert not rbac.can(desk, rbac.Action.MANAGE_MEMBERS, space.pk), "fixture fell back to a members role"
    desk_client, manager_client = bearer_client(desk), bearer_client(manager)
    assert _members(desk_client, space, q="rev960-borrower") == [person.pk]  # control: the desk can search
    assert _members(manager_client, space, q="rev960-secret@") == [person.pk]  # manager may match e-mail
    assert _members(desk_client, space, q="rev960-secret@") == []  # desk must not
