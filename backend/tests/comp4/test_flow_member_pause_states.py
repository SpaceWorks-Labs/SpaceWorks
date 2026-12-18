"""FLOW-MEMBER (decision 1139): the member's own pause route in each pause state, with exact statuses.

A member may start a pause only when none is active, may end only their own, and never one staff imposed.
"""
import pytest
from rest_framework.test import APIClient

from apps.makerspaces.models_membership_freeze import MembershipFreeze
from tests.comp4.test_membership_freeze import member_url, start, tomorrow_plus, world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]


def test_member_start_when_a_pause_is_already_active_is_400_and_adds_no_second_row(world):  # noqa: F811
    space, _admin, client, user, membership, _plan, _term = world
    member = authenticated_client(user)
    assert member.post(member_url(space), {"resume_on": tomorrow_plus(7)}, format="json").status_code == 201
    again = member.post(member_url(space), {"resume_on": tomorrow_plus(9)}, format="json")
    assert again.status_code == 400
    assert MembershipFreeze.objects.filter(membership=membership, status="active").count() == 1
    assert member.delete(member_url(space)).status_code == 200
    assert member.post(member_url(space), {"resume_on": tomorrow_plus(7)}, format="json").status_code == 201  # after it ended


def test_member_start_while_staff_imposed_pause_is_active_is_400(world):  # noqa: F811
    space, _admin, client, user, membership, _plan, _term = world
    assert start(client, space, membership, reason="damage").status_code == 201
    refused = authenticated_client(user).post(member_url(space), {"resume_on": tomorrow_plus(7)}, format="json")
    assert refused.status_code == 400
    assert MembershipFreeze.objects.filter(membership=membership, status="active").count() == 1


def test_member_end_with_no_active_pause_is_404_and_changes_nothing(world):  # noqa: F811
    space, _admin, _client, user, _membership, _plan, _term = world
    refused = authenticated_client(user).delete(member_url(space))
    assert refused.status_code == 404
    assert not MembershipFreeze.objects.exists()


def test_anonymous_is_401_on_the_member_pause_route(world):  # noqa: F811
    space, *_ = world
    assert APIClient().post(member_url(space), {"resume_on": tomorrow_plus(7)}, format="json").status_code == 401
    assert APIClient().delete(member_url(space)).status_code == 401
    assert not MembershipFreeze.objects.exists()
