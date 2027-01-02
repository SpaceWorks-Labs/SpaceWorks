"""CEN-AE defect 1 (FIX-W5-B): the legacy /api/public/ public reads answer a signed-in browser member exactly like an anonymous caller.

`surface_policy.enforce_request` used to admit only the `public-inventory` GET, so categories, stats and the watch route answered a signed-in
member 403 "A delegated authority source is required" while the same routes answered anonymous 200/404.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import SpaceWorksRefreshToken
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


def _member_client():
    token = SpaceWorksRefreshToken.for_user(User.objects.create_user("legacy-public-member"))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
    return client


@pytest.mark.parametrize("suffix", ["inventory/", "inventory/categories/", "stats/"])
def test_legacy_public_reads_answer_a_signed_in_member_like_anonymous(suffix):
    space = Makerspace.objects.create(name="Legacy public", slug="legacy-public")
    url = f"/api/public/{space.slug}/{suffix}"
    anonymous = APIClient().get(url)
    member = _member_client().get(url)
    assert member.status_code == anonymous.status_code, (suffix, member.status_code, member.content)
    assert member.status_code != 403


def test_legacy_watch_route_is_not_refused_as_a_delegated_authority_route():
    space = Makerspace.objects.create(name="Legacy watch", slug="legacy-watch")
    response = _member_client().post(f"/api/public/{space.slug}/inventory/999999/watch/")
    assert "delegated authority" not in str(response.content), response.content
