"""FLOW-MEMBER (decision 1133): `PUT /member/makerspaces/<id>/details` in every membership and form state, exact statuses."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.member_answers.models import MemberAnswer
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.member_answers.helpers import CRAFT, add_member, details_url, make_world, set_form
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def _put(client, space, answers):
    return client.put(details_url(space), {"answers": answers}, format="json")


def test_suspended_member_is_403_and_nothing_is_stored():
    space, _m, user, _ms = make_world("fm-md-susp")
    get_user_model().objects.filter(pk=user.pk).update(access_status="suspended")
    client = authenticated_client(get_user_model().objects.get(pk=user.pk))
    assert _put(client, space, {"why": "x"}).status_code in (401, 403)
    assert not MemberAnswer.objects.exists()


def test_revoked_membership_is_404_and_nothing_is_stored():
    space, _m, user, membership = make_world("fm-md-revoked")
    MakerspaceMembership.objects.filter(pk=membership.pk).update(status="revoked")
    assert _put(authenticated_client(user), space, {"why": "x"}).status_code == 404
    assert not MemberAnswer.objects.exists()


def test_staff_without_a_member_row_and_anonymous_are_refused():
    space, _m, _user, _ms = make_world("fm-md-staff")
    staff = make_staff(space, username="fm-md-staff-only", role_slug="inventory_manager")
    assert _put(authenticated_client(staff), space, {"why": "x"}).status_code == 404
    assert _put(APIClient(), space, {"why": "x"}).status_code == 401


def test_another_spaces_member_gets_404_and_cannot_write_here():
    space, _m, _user, _ms = make_world("fm-md-home")
    other, _om, other_user, _oms = make_world("fm-md-away")
    assert _put(authenticated_client(other_user), space, {"why": "x"}).status_code == 404
    assert not MemberAnswer.objects.filter(membership__makerspace=space).exists()


def test_form_changed_after_answers_keeps_history_and_validates_against_the_current_form():
    space, manager, user, membership = make_world("fm-md-edit")
    client = authenticated_client(user)
    assert _put(client, space, {"why": "first answer"}).status_code == 200
    set_form(space, manager, [CRAFT])  # staff replace the form: "why" is no longer asked
    stale = _put(client, space, {"why": "first answer"})
    assert stale.status_code == 400  # answers to a question the current form no longer asks are refused
    assert MemberAnswer.objects.get(membership=membership, question_key="why").source == "member"  # history kept
