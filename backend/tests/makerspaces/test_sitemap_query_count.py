"""aud-security-3 PS-F1: the public sitemap costs the same number of queries however many members the spaces have."""
import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.models_profiles import PublicHandle

pytestmark = pytest.mark.django_db


def _people(space, start, count):
    for n in range(start, start + count):
        user = User.objects.create_user(username=f"map.person{n}", email=f"map{n}@example.test")
        account_profile_for(user)
        PublicHandle.objects.update_or_create(user=user, defaults={"handle": f"map.person{n}",
                                                                   "changed_at": timezone.now()})
        MakerspaceMembership.objects.create(makerspace=space, user=user, role="custom",
                                            assigned_role=space.roles.get(slug="member"), activated_at=timezone.now())


def _read():
    cache.clear()
    with CaptureQueriesContext(connection) as queries:
        response = APIClient().get("/sitemap.xml")
    assert response.status_code == 200
    return response.content.decode().count("/@map.person"), len(queries)


def test_the_query_count_does_not_grow_with_members(settings):
    settings.INFRA_HOSTS = ["testserver", "localhost"]
    settings.PUBLIC_APP_BASE_URL = "http://testserver"
    space = Makerspace.objects.create(name="Mapped", slug="mapped", public_site_enabled=True,
                                      enabled_modules=["member_accounts", "membership"])
    _people(space, 0, 2)
    listed, before = _read()
    assert listed == 2
    _people(space, 2, 30)
    listed, after = _read()
    assert (listed, after) == (32, before)
