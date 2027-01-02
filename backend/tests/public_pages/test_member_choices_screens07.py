"""screens-07 F19: a team section picks people by name, and only people anyone can already see."""
import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.models_profiles import MemberProfile, PublicHandle
from apps.makerspaces.public_page_member_choices import member_choices
from tests.accounts.account_factories import make_membership

pytestmark = pytest.mark.django_db


def person(space, name, *, public=True, handle=True, status="active"):
    user = User.objects.create_user(username=f"u-{name.lower()}", password="test-only-password", display_name=name)
    make_membership(user, space, status=status)
    profile = account_profile_for(user)
    profile.is_visible, profile.public_visible = True, public
    profile.public_consented_at = timezone.now() if public else None
    profile.save()
    if handle:
        PublicHandle.objects.update_or_create(user=user, defaults={"handle": f"h-{name.lower()}", "changed_at": timezone.now()})
    else:
        PublicHandle.objects.filter(user=user).delete()
    return user


def test_only_public_active_members_of_the_space_are_offered():
    space = Makerspace.objects.create(name="Lab", slug="choices-lab")
    other = Makerspace.objects.create(name="Other", slug="choices-other")
    asha = person(space, "Asha")
    person(space, "Hidden", public=False)
    person(space, "Nohandle", handle=False)
    person(space, "Gone", status="revoked")
    person(other, "Elsewhere")
    assert member_choices([space]) == [{
        "profile_id": MemberProfile.objects.get(membership__user=asha, membership__makerspace=space).pk,
        "name": "Asha", "handle": "h-asha"}]
    assert member_choices([]) == []


def test_the_editor_answer_carries_the_choices(page_owner, client):
    from rest_framework.test import APIClient
    space, manager = page_owner
    person(space, "Asha")
    api = APIClient()
    api.force_authenticate(manager)
    body = api.get(f"/api/v1/admin/makerspaces/{space.pk}/public-page/").json()
    assert "Asha" in [row["name"] for row in body["member_choices"]]
    assert body["member_choices_cut"] is False


def test_a_list_that_is_not_everyone_says_so(monkeypatch):
    """screens-07 r2 F8: member 501 read as "No member with a public profile matches"."""
    from apps.makerspaces import public_page_member_choices as choices
    space = Makerspace.objects.create(name="Big", slug="choices-big")
    person(space, "Asha")
    person(space, "Ben")
    monkeypatch.setattr(choices, "LIMIT", 1)
    state = choices.choices_state([space])
    assert [row["name"] for row in state["member_choices"]] == ["Asha"] and state["member_choices_cut"] is True
    monkeypatch.setattr(choices, "LIMIT", 2)
    assert choices.choices_state([space])["member_choices_cut"] is False
