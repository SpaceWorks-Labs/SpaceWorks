"""SECURITY-REVIEW-JOIN F-4: any member who shares a space can put their published project on someone's public page.

There is no confirm step, no opt-out and no notification; a person who removes themselves can be re-added at once.
Re-adding someone who left must be refused (test FAILS: 200).
"""
import pytest

from tests.showcase.conftest import *  # noqa: F401,F403 -- fixtures: ada, grace, spaces
from tests.showcase.conftest import client_for

pytestmark = pytest.mark.django_db
PROJECTS = "/api/v1/member/projects"


def test_removed_teammate_cannot_be_re_added(ada, grace):
    created = client_for(ada).post(PROJECTS, {"title": "Spam", "public_visible": True}, format="json")
    url = f"{PROJECTS}/{created.data['id']}"
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 200
    assert client_for(grace).delete(f"{url}/teammates/{grace.pk}").status_code == 204
    again = client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    assert again.status_code in (400, 403, 404), again.status_code
